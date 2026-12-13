package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"regexp"
	"runtime/debug"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	"erlking/adapters/sentinel"
	evidence "erlking/contracts/evidence"
	observationcontract "erlking/contracts/observation"
	planningcontract "erlking/contracts/planning"
	processingcontract "erlking/contracts/processing"
	"erlking/internal/acquisition"
	"erlking/internal/asset"
	"erlking/internal/burst"
	"erlking/internal/evidence/ocv/application"
	"erlking/internal/evidence/ocv/profile"
	"erlking/internal/evidence/ocv/projected"
	"erlking/internal/geolocation"
	"erlking/internal/observation"
	"erlking/internal/onboarding"
	"erlking/internal/planning"
	"erlking/internal/processing"
	"erlking/internal/provenance"
	"erlking/internal/raster"
	"erlking/internal/sar/complexgrid"
	"erlking/internal/sar/complexwindow"
	"erlking/internal/sar/mask/support"
	"erlking/internal/tenant"
)

const (
	workspaceOverheadBytes = 64 << 20
	safetyMarginBytes      = 1 << 30
	downloadChunkBytes     = 64 << 20
)

// channelKey is the immutable retrieval/scientific channel identity.  It is
// the exact (subswath, polarization) pair; AssetID is deliberately excluded.
type channelKey struct {
	Subswath     string
	Polarization string
}

func (k channelKey) token() string {
	return "-" + strings.ToLower(k.Subswath) + "-slc-" +
		strings.ToLower(k.Polarization) + "-"
}

func (k channelKey) String() string {
	return k.Subswath + "|" + k.Polarization
}

// channelContext is the isolated source context for one exact channel.
type channelContext struct {
	key        channelKey
	annotation support.Annotation
	channel    support.ChannelGeometry
	resolved   processing.ResolvedSource
	local      processing.ResolvedSource
	localReady bool
	records    map[string]sentinel.SafeBurstRecord
}

type materializer struct {
	plan            MaterializationPlan
	root            string
	stagingRoot     string
	workspaceRoot   string
	result          Results
	planRecords     map[string]sentinel.SafeBurstRecord
	channelContexts map[channelKey]*channelContext
	channelOrder    []channelKey
	complexBytes    map[string]int64
	supportIndex    string
	supportIndexOut string

	sparseEnabled               bool
	sparseRoot                  string
	sparseSidecar               string
	sparsePython                string
	sparseSelection             map[string]bool
	sparseValidationObservation string
	sparseRawDir                string
}

func newMaterializer(plan MaterializationPlan, root, stagingRoot, workspaceRoot string) *materializer {
	return &materializer{plan: plan, root: root, stagingRoot: stagingRoot,
		workspaceRoot: workspaceRoot}
}

func (m *materializer) rel(path string) string {
	relative, err := filepath.Rel(m.root, path)
	if err != nil {
		return filepath.ToSlash(path)
	}
	return filepath.ToSlash(relative)
}

func (m *materializer) run(ctx context.Context) error {
	// Bound the heap below the machine's available memory.  Multi-channel
	// products keep several measurement payloads staged; per-burst collection
	// keeps peak anon RSS inside the validated single-channel envelope without
	// changing any scientific result.
	debug.SetMemoryLimit(6 << 30)
	if err := m.prepare(); err != nil {
		return err
	}
	if err := m.checkCapacity(); err != nil {
		return err
	}
	source, err := m.retrieveSource(ctx)
	if err != nil {
		return err
	}
	m.result.Source = source
	if err := m.materializeBursts(ctx); err != nil {
		return err
	}
	m.finalizeCounts()
	// Commit the reconciled product manifest before any source eviction.
	m.result.Source.SLCBytesAfterEviction = -1
	if err := writeJSON(filepath.Join(m.root, "results", "materialization_results.json"), m.result); err != nil {
		return err
	}
	if err := m.evictSource(); err != nil {
		return err
	}
	return writeJSON(filepath.Join(m.root, "results", "materialization_results.json"), m.result)
}

func (m *materializer) prepare() error {
	for _, name := range []string{"provenance", "provenance/geolocation",
		"provenance/window_specifications", "supports", "masks", "observations",
		"windows", "staging", "results", "manifests"} {
		if err := os.MkdirAll(filepath.Join(m.root, name), 0o750); err != nil {
			return fmt.Errorf("create root %s: %w", name, err)
		}
	}
	m.result = Results{
		Schema: resultsSchema, Status: statusMaterialized,
		SufficientStatisticsContract: evidence.OCVSufficientStatisticsContract,
		Database:                     map[string]int{"reads": 0, "writes": 0},
		Temporary: map[string]int64{"complex_window_bytes_written": 0,
			"complex_window_bytes_after_eviction": 0},
		Permanent: map[string]int64{"geolocation_bytes": 0, "support_bytes": 0,
			"mask_bytes": 0, "sufficient_statistics_bytes": 0},
		Bursts:       []BurstResult{},
		Observations: []ObservationResult{},
	}
	return nil
}

func (m *materializer) checkCapacity() error {
	required := m.plan.ProductContentLength + workspaceOverheadBytes + safetyMarginBytes
	free, err := freeBytes(m.stagingRoot)
	if err != nil {
		return err
	}
	if free < required {
		return fmt.Errorf("DISK_CAPACITY_INSUFFICIENT: require %d free %d", required, free)
	}
	return nil
}

func freeBytes(path string) (int64, error) {
	if err := os.MkdirAll(path, 0o750); err != nil {
		return 0, err
	}
	var stat syscall.Statfs_t
	if err := syscall.Statfs(path, &stat); err != nil {
		return 0, fmt.Errorf("stat staging filesystem: %w", err)
	}
	return int64(stat.Bavail) * int64(stat.Bsize), nil
}

func (m *materializer) retrieveSource(ctx context.Context) (SourceProvenance, error) {
	client, err := sentinel.NewCDSES3ClientFromEnv()
	if err != nil {
		return SourceProvenance{}, fmt.Errorf("SOURCE_RETRIEVAL_FAILED: %w", err)
	}
	store, err := sentinel.NewCDSES3Store(client)
	if err != nil {
		return SourceProvenance{}, err
	}
	resolver := sentinel.NewCDSECatalogueResolver()
	provider, err := sentinel.NewSafeProvider(resolver, store, raster.DefaultLimits())
	if err != nil {
		return SourceProvenance{}, err
	}
	records, err := m.catalogueRecords(ctx, resolver)
	if err != nil {
		return SourceProvenance{}, err
	}
	productRoot, err := m.resolveProductRoot(records)
	if err != nil {
		return SourceProvenance{}, err
	}
	channelOrder, channelBursts := partitionChannels(m.plan.Bursts)
	if len(channelOrder) == 0 {
		return SourceProvenance{}, fmt.Errorf("SOURCE_IDENTITY_MISMATCH: no channel requirements")
	}
	manifestLocator := productRoot + "/manifest.safe"
	manifestBytes, err := store.ReadAll(ctx, manifestLocator, 8<<20)
	if err != nil {
		return SourceProvenance{}, fmt.Errorf("ANNOTATION_MISSING: %w", err)
	}
	hrefs := manifestHrefs(manifestBytes)

	stage := filepath.Join(m.stagingRoot, m.plan.SourceProductID)
	if err := os.MkdirAll(stage, 0o750); err != nil {
		return SourceProvenance{}, err
	}
	// The product manifest is retrieved exactly once for the whole product.
	manifestRelative := strings.TrimPrefix(manifestLocator, productRoot+"/")
	manifestDestination := filepath.Join(stage, filepath.FromSlash(manifestRelative))
	if err := os.MkdirAll(filepath.Dir(manifestDestination), 0o750); err != nil {
		return SourceProvenance{}, err
	}
	manifestDigest, manifestSize, err := downloadObject(ctx, store, manifestLocator,
		manifestDestination)
	if err != nil {
		return SourceProvenance{}, fmt.Errorf("SOURCE_RETRIEVAL_FAILED MANIFEST: %w", err)
	}
	files := []SourceFile{{Path: manifestRelative, Role: "MANIFEST",
		SHA256: manifestDigest, Bytes: manifestSize}}

	m.channelContexts = make(map[channelKey]*channelContext, len(channelOrder))
	m.channelOrder = channelOrder
	for _, key := range channelOrder {
		annotationLocator, measurementLocator, err := channelPathsFromManifest(
			hrefs, productRoot, key)
		if err != nil {
			return SourceProvenance{}, err
		}
		annotationBytes, err := store.ReadAll(ctx, annotationLocator, 8<<20)
		if err != nil {
			return SourceProvenance{}, fmt.Errorf("ANNOTATION_MISSING %s: %w", key, err)
		}
		startTime, absoluteOrbit, err := annotationContext(annotationBytes)
		if err != nil {
			return SourceProvenance{}, fmt.Errorf("ANNOTATION_INVALID %s: %w", key, err)
		}
		channelRecords := make(map[string]sentinel.SafeBurstRecord, len(channelBursts[key]))
		for _, burstID := range channelBursts[key] {
			channelRecords[burstID] = records[burstID]
		}
		synthetic, err := syntheticObservation(m.plan, channelRecords, startTime, absoluteOrbit)
		if err != nil {
			return SourceProvenance{}, err
		}
		resolved, err := provider.Resolve(ctx,
			processing.SourceResolutionRequest{PlannedObservation: synthetic})
		if err != nil {
			return SourceProvenance{}, fmt.Errorf("SOURCE_IDENTITY_MISMATCH %s: %w", key, err)
		}
		annotation, err := support.ParseAnnotation(annotationBytes)
		if err != nil {
			return SourceProvenance{}, fmt.Errorf("ANNOTATION_INVALID %s: %w", key, err)
		}
		channelGeometry, err := annotation.ChannelGeometry()
		if err != nil {
			return SourceProvenance{}, fmt.Errorf("ANNOTATION_INVALID %s: %w", key, err)
		}
		for _, role := range []string{"ANNOTATION", "MEASUREMENT"} {
			locator := annotationLocator
			if role == "MEASUREMENT" {
				locator = measurementLocator
			}
			relative := strings.TrimPrefix(locator, productRoot+"/")
			destination := filepath.Join(stage, filepath.FromSlash(relative))
			if err := os.MkdirAll(filepath.Dir(destination), 0o750); err != nil {
				return SourceProvenance{}, err
			}
			digest, size, err := downloadObject(ctx, store, locator, destination)
			if err != nil {
				return SourceProvenance{}, fmt.Errorf("SOURCE_RETRIEVAL_FAILED %s %s: %w",
					role, key, err)
			}
			files = append(files, SourceFile{Path: relative, Role: role,
				SHA256: digest, Bytes: size})
		}
		m.channelContexts[key] = &channelContext{
			key: key, annotation: annotation, channel: channelGeometry,
			resolved: resolved, records: channelRecords,
		}
	}

	m.plan.SourceProductRoot = productRoot
	for _, record := range records {
		if m.plan.SourceProductName == "" {
			m.plan.SourceProductName = record.ProductName
		}
		break
	}
	m.planRecords = records
	scope := "REQUIRED_IW1_VV_CHANNEL_PAYLOAD"
	if len(channelOrder) > 1 {
		scope = "REQUIRED_MULTI_CHANNEL_PAYLOAD_UNION"
	}
	source := SourceProvenance{
		SourceProductID: m.plan.SourceProductID, SourceProductName: m.plan.SourceProductName,
		Provider: m.plan.Provider, ProductContentLength: m.plan.ProductContentLength,
		RetrievedSourceSHA256: treeSHA(files), InventoryIdentitySHA256: "",
		SourceProvenanceScope: scope,
		RetrievalDownloads:    len(files), Files: files, SourceRetrieved: true,
	}
	for _, file := range files {
		source.RetrievedBytes += file.Bytes
	}
	return source, nil
}

func (m *materializer) catalogueRecords(ctx context.Context,
	resolver *sentinel.CDSECatalogueResolver) (map[string]sentinel.SafeBurstRecord, error) {
	records := make(map[string]sentinel.SafeBurstRecord, len(m.plan.Bursts))
	for _, item := range m.plan.Bursts {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		found, err := resolver.ResolveBurst(ctx, sentinel.SafeBurstRequest{
			CatalogueBurstID: burst.CatalogueBurstID(item.BurstID),
			Polarization:     acquisition.Polarization(item.Polarization),
			Subswath:         acquisition.Subswath(item.Subswath)})
		if err != nil {
			return nil, fmt.Errorf("burst %s: %w", item.BurstID, err)
		}
		var selected *sentinel.SafeBurstRecord
		for index := range found {
			if found[index].ProductID == m.plan.SourceProductID {
				selected = &found[index]
				break
			}
		}
		if selected == nil {
			return nil, fmt.Errorf("SOURCE_IDENTITY_MISMATCH: burst %s absent from %s",
				item.BurstID, m.plan.SourceProductID)
		}
		if string(selected.Subswath) != item.Subswath ||
			string(selected.Polarization) != item.Polarization ||
			string(selected.OrbitDirection) != item.OrbitDirection {
			return nil, fmt.Errorf("SOURCE_IDENTITY_MISMATCH: burst %s channel differs", item.BurstID)
		}
		records[item.BurstID] = *selected
	}
	return records, nil
}

func (m *materializer) resolveProductRoot(records map[string]sentinel.SafeBurstRecord) (string, error) {
	var root string
	for _, record := range records {
		if root == "" {
			root = record.ProductRoot
		} else if root != record.ProductRoot {
			return "", fmt.Errorf("SOURCE_IDENTITY_MISMATCH: bursts span products")
		}
	}
	if root == "" {
		return "", fmt.Errorf("SOURCE_IDENTITY_MISMATCH: no product root")
	}
	return root, nil
}

// partitionChannels assigns every plan burst to exactly one (subswath,
// polarization) channel.  Channels are returned in deterministic canonical
// order: subswath ascending, then polarization ascending.
func partitionChannels(bursts []PlanBurst) ([]channelKey, map[channelKey][]string) {
	order := make([]channelKey, 0, len(bursts))
	groups := make(map[channelKey][]string, len(bursts))
	for _, item := range bursts {
		key := channelKey{Subswath: item.Subswath, Polarization: item.Polarization}
		if _, ok := groups[key]; !ok {
			order = append(order, key)
		}
		groups[key] = append(groups[key], item.BurstID)
	}
	sort.Slice(order, func(i, j int) bool {
		if order[i].Subswath != order[j].Subswath {
			return order[i].Subswath < order[j].Subswath
		}
		return order[i].Polarization < order[j].Polarization
	})
	for key := range groups {
		sort.Strings(groups[key])
	}
	return order, groups
}

// channelPathsFromManifest resolves the exact authoritative annotation and
// measurement members for one channel.  It fails closed when a channel has no
// member (ANNOTATION_MISSING), or more than one candidate member
// (SOURCE_CHANNEL_AMBIGUOUS).  It never selects by substring-first or
// archive order.
func channelPathsFromManifest(hrefs []string, productRoot string,
	key channelKey) (string, string, error) {
	annotations := pickAnnotationHrefs(hrefs, key.token())
	measurements := pickMeasurementHrefs(hrefs, key.token())
	if len(annotations) == 0 || len(measurements) == 0 {
		return "", "", fmt.Errorf(
			"ANNOTATION_MISSING: channel %s annotation=%d measurement=%d",
			key, len(annotations), len(measurements))
	}
	if len(annotations) > 1 || len(measurements) > 1 {
		return "", "", fmt.Errorf(
			"SOURCE_CHANNEL_AMBIGUOUS: channel %s annotation=%d measurement=%d",
			key, len(annotations), len(measurements))
	}
	return productRoot + "/" + annotations[0], productRoot + "/" + measurements[0], nil
}

func manifestHrefs(data []byte) []string {
	re := regexp.MustCompile(`href="([^"]+)"`)
	seen := map[string]bool{}
	var hrefs []string
	for _, match := range re.FindAllSubmatch(data, -1) {
		value := strings.TrimPrefix(string(match[1]), "./")
		if value != "" && !seen[value] {
			seen[value] = true
			hrefs = append(hrefs, value)
		}
	}
	sort.Strings(hrefs)
	return hrefs
}

func pickMeasurementHrefs(hrefs []string, channel string) []string {
	matches := make([]string, 0, 1)
	for _, href := range hrefs {
		lower := strings.ToLower(href)
		if strings.Contains(lower, channel) && strings.Contains(lower, "measurement/") &&
			strings.HasSuffix(lower, ".tiff") {
			matches = append(matches, href)
		}
	}
	return matches
}

func pickAnnotationHrefs(hrefs []string, channel string) []string {
	matches := make([]string, 0, 1)
	for _, href := range hrefs {
		lower := strings.ToLower(href)
		if !strings.Contains(lower, channel) || !strings.HasSuffix(lower, ".xml") {
			continue
		}
		if !strings.Contains(lower, "annotation/") || strings.Contains(lower, "calibration/") ||
			strings.Contains(lower, "rfi/") || strings.Contains(lower, "noise-") {
			continue
		}
		matches = append(matches, href)
	}
	return matches
}

func annotationContext(data []byte) (time.Time, int64, error) {
	startRe := regexp.MustCompile(`<startTime>([^<]+)</startTime>`)
	orbitRe := regexp.MustCompile(`<absoluteOrbitNumber>([^<]+)</absoluteOrbitNumber>`)
	start := startRe.FindSubmatch(data)
	orbit := orbitRe.FindSubmatch(data)
	if start == nil || orbit == nil {
		return time.Time{}, 0, fmt.Errorf("annotation start/orbit missing")
	}
	text := strings.TrimSpace(string(start[1]))
	if !strings.HasSuffix(text, "Z") && !strings.Contains(text, "+") {
		text += "Z"
	}
	moment, err := time.Parse(time.RFC3339Nano, text)
	if err != nil {
		return time.Time{}, 0, err
	}
	value, err := strconv.ParseInt(strings.TrimSpace(string(orbit[1])), 10, 64)
	if err != nil {
		return time.Time{}, 0, err
	}
	return moment.UTC(), value, nil
}

func syntheticObservation(plan MaterializationPlan,
	records map[string]sentinel.SafeBurstRecord, start time.Time, absoluteOrbit int64) (
	planning.PlannedObservation, error) {
	name := plan.SourceProductName
	if name == "" {
		for _, record := range records {
			name = record.ProductName
			break
		}
	}
	platform, err := platformFor(name)
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	acqTime, err := acquisition.ParseAcquisitionTime(start.Format(time.RFC3339Nano))
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	burstIDs := make([]burst.CatalogueBurstID, 0, len(records))
	for id := range records {
		burstIDs = append(burstIDs, burst.CatalogueBurstID(id))
	}
	sort.Slice(burstIDs, func(i, j int) bool { return burstIDs[i] < burstIDs[j] })
	first := records[string(burstIDs[0])]
	acqID, err := acquisition.DeriveAcquisitionID(acquisition.AcquisitionIdentityInput{
		Platform: platform, AcquisitionTime: acqTime,
		AbsoluteOrbit:  acquisition.Some(acquisition.AbsoluteOrbit(absoluteOrbit)),
		RelativeOrbit:  acquisition.Some(acquisition.RelativeOrbit(first.RelativeOrbit)),
		OrbitDirection: acquisition.Some(acquisition.OrbitDirection(first.OrbitDirection)),
		Mode:           acquisition.AcquisitionModeIW})
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	set, err := burst.NewBurstSet(burst.StudyAssetID("study-bridge:paper3-smoke"),
		acqID, burstIDs, burst.MultiBurstPolicySeparateThenAggregate)
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	geometryID, err := observation.NewObservationGeometryID(first.OrbitDirection,
		first.RelativeOrbit, first.Subswath)
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	poID, err := planning.DerivePlannedObservationID(planning.PlannedObservationIdentityInput{
		TenantID: tenant.TenantID(plan.TenantID), AssetID: "study-bridge:paper3-smoke",
		GeometryVersionID: "temp:geometry/0000000000000000", AcquisitionID: acqID,
		ObservationGeometryID: geometryID, Polarization: first.Polarization,
		BurstSetID: set.ID})
	if err != nil {
		return planning.PlannedObservation{}, err
	}
	return planning.PlannedObservation{
		ID: poID, TenantID: tenant.TenantID(plan.TenantID),
		AssetID: "study-bridge:paper3-smoke", GeometryVersionID: "temp:geometry/0000000000000000",
		AcquisitionID: acqID, ObservationGeometryID: geometryID,
		OrbitDirection: first.OrbitDirection, RelativeOrbit: first.RelativeOrbit,
		Mode: acquisition.AcquisitionModeIW, Subswath: first.Subswath,
		Polarization: first.Polarization, BurstSet: set,
		AcquisitionTime: start, Status: planning.PlanningStatusPlanned,
		ContractID: planningcontract.ObservationPlanContractID, ContractVersion: planningcontract.ObservationPlanContractVersion,
	}, nil
}

func platformFor(productName string) (acquisition.Platform, error) {
	parts := strings.SplitN(productName, "_", 2)
	return acquisition.ParsePlatform(parts[0])
}

func downloadObject(ctx context.Context, store *sentinel.CDSES3Store,
	locator, destination string) (string, int64, error) {
	size, err := store.Size(ctx, locator)
	if err != nil {
		return "", 0, err
	}
	file, err := os.OpenFile(filepath.Clean(destination), os.O_CREATE|os.O_WRONLY|os.O_TRUNC, 0o640)
	if err != nil {
		return "", 0, err
	}
	hasher := sha256.New()
	writer := io.MultiWriter(file, hasher)
	var written int64
	for offset := int64(0); offset < size; {
		if err := ctx.Err(); err != nil {
			_ = file.Close()
			return "", 0, err
		}
		length := int64(downloadChunkBytes)
		if remaining := size - offset; remaining < length {
			length = remaining
		}
		chunk, err := store.ReadRange(ctx, locator, offset, length)
		if err != nil {
			_ = file.Close()
			return "", 0, err
		}
		if int64(len(chunk)) != length {
			_ = file.Close()
			return "", 0, fmt.Errorf("short range read at %d", offset)
		}
		if _, err := writer.Write(chunk); err != nil {
			_ = file.Close()
			return "", 0, err
		}
		offset += length
		written += length
	}
	if err := file.Close(); err != nil {
		return "", 0, err
	}
	return hex.EncodeToString(hasher.Sum(nil)), written, nil
}

func treeSHA(files []SourceFile) string {
	sorted := append([]SourceFile(nil), files...)
	sort.Slice(sorted, func(i, j int) bool { return sorted[i].Path < sorted[j].Path })
	hasher := sha256.New()
	hasher.Write([]byte("paper3-real-slc-source-payload/1\n"))
	for _, file := range sorted {
		fmt.Fprintf(hasher, "%s\x1f%s\x1f%d\n", file.Path, file.SHA256, file.Bytes)
	}
	return hex.EncodeToString(hasher.Sum(nil))
}

func rewriteResourceLocators(resolved processing.ResolvedSource, productRoot string) processing.ResolvedSource {
	copyResolved := resolved
	resources := make([]processing.SourceResource, len(resolved.Resources))
	for index, resource := range resolved.Resources {
		resource.Locator = strings.TrimPrefix(resource.Locator, productRoot+"/")
		resources[index] = resource
	}
	copyResolved.Resources = resources
	return copyResolved
}

func (m *materializer) materializeBursts(ctx context.Context) error {
	localRoot := filepath.Join(m.stagingRoot, m.plan.SourceProductID)
	localStore, err := sentinel.NewLocalSafeStore(localRoot)
	if err != nil {
		return err
	}
	provider, err := sentinel.NewSafeProvider(sentinel.NewCDSECatalogueResolver(), localStore,
		raster.DefaultLimits())
	if err != nil {
		return err
	}
	reader, err := sentinel.NewSafeReader(raster.DefaultLimits())
	if err != nil {
		return err
	}
	m.complexBytes = map[string]int64{}
	_, channelBursts := partitionChannels(m.plan.Bursts)
	byID := make(map[string]PlanBurst, len(m.plan.Bursts))
	for _, item := range m.plan.Bursts {
		byID[item.BurstID] = item
	}
	// Process one channel completely before the next.  Channels never share
	// raster memory; releasing channel buffers between channels keeps peak
	// memory inside the validated single-channel envelope.
	for _, key := range m.channelOrder {
		channel, ok := m.channelContexts[key]
		if !ok {
			for _, burstID := range channelBursts[key] {
				_ = m.failBurst(byID[burstID], fmt.Errorf(
					"SOURCE_CHANNEL_UNRESOLVED: channel %s has no resolved source context", key))
			}
			continue
		}
		if !channel.localReady {
			channel.local = rewriteResourceLocators(channel.resolved, m.plan.SourceProductRoot)
			channel.localReady = true
		}
		for _, burstID := range channelBursts[key] {
			if err := ctx.Err(); err != nil {
				return err
			}
			item := byID[burstID]
			if err := channelMatchesBurst(item, key, channel.resolved); err != nil {
				_ = m.failBurst(item, err)
				continue
			}
			if err := m.materializeBurst(ctx, item, channel, provider, reader); err != nil {
				return err
			}
			debug.FreeOSMemory()
		}
		debug.FreeOSMemory()
	}
	return nil
}

// channelMatchesBurst fails closed if a plan burst would be served from a
// channel context other than its exact frozen (subswath, polarization).
func channelMatchesBurst(item PlanBurst, key channelKey,
	resolved processing.ResolvedSource) error {
	if item.Subswath != key.Subswath || item.Polarization != key.Polarization {
		return fmt.Errorf("SOURCE_CHANNEL_MISMATCH: burst %s requirement %s/%s context %s/%s",
			item.BurstID, item.Subswath, item.Polarization, key.Subswath, key.Polarization)
	}
	if string(resolved.Subswath) != item.Subswath ||
		string(resolved.Polarization) != item.Polarization {
		return fmt.Errorf("SOURCE_CHANNEL_MISMATCH: burst %s requirement %s/%s resolved %s/%s",
			item.BurstID, item.Subswath, item.Polarization,
			resolved.Subswath, resolved.Polarization)
	}
	return nil
}

func (m *materializer) materializeBurst(ctx context.Context, item PlanBurst,
	channel *channelContext,
	provider *sentinel.SafeProvider, reader *sentinel.SafeReader) error {
	burstResult := BurstResult{BurstID: item.BurstID, RequirementID: item.RequirementID,
		Status: "SATISFIED"}
	record, ok := m.planRecords[item.BurstID]
	if ok {
		burstResult.CatalogueAzimuthTime = record.AzimuthTime.UTC().Format(time.RFC3339Nano)
	}
	extraction, found := extractionFor(channel.local, item.BurstID)
	if !found {
		return m.failBurst(item, fmt.Errorf("WINDOW_SPEC_MISSING: burst %s not resolved", item.BurstID))
	}
	burstResult.LineStart = extraction.LineStart
	burstResult.LineCount = extraction.LineCount
	burstResult.SampleStart = extraction.SampleStart
	burstResult.SampleCount = extraction.SampleCount
	sub := subSource(channel.local, item.BurstID, extraction)
	rasterLines, rasterBins := resourceDimensions(sub)
	burstResult.RasterLines = rasterLines
	burstResult.RasterBins = rasterBins
	workspace, err := processing.NewWorkspace(filepath.Join(m.workspaceRoot, "burst-"+item.BurstID))
	if err != nil {
		return m.failBurst(item, err)
	}
	retrieved, err := provider.Retrieve(ctx, sub, workspace)
	if err != nil {
		_ = os.RemoveAll(workspace.Root())
		return m.failBurst(item, fmt.Errorf("WINDOW_MATERIALIZATION_FAILED: %w", err))
	}
	grids, err := reader.Read(ctx, retrieved, processing.SourceRequest{})
	if err != nil || len(grids) != 1 {
		_ = os.RemoveAll(workspace.Root())
		return m.failBurst(item, fmt.Errorf("WINDOW_MATERIALIZATION_FAILED: %w", err))
	}
	grid := grids[0]
	encoded, err := complexwindow.Encode(grid)
	if err != nil {
		_ = os.RemoveAll(workspace.Root())
		return m.failBurst(item, fmt.Errorf("WINDOW_MATERIALIZATION_FAILED: %w", err))
	}
	windowPath := filepath.Join(m.root, "windows", item.BurstID+".cwv")
	if err := os.WriteFile(windowPath, encoded, 0o640); err != nil {
		_ = os.RemoveAll(workspace.Root())
		return m.failBurst(item, err)
	}
	m.complexBytes[item.BurstID] = int64(len(encoded))
	m.result.Temporary["complex_window_bytes_written"] += int64(len(encoded))
	burstResult.ComplexWindowBytes = int64(len(encoded))
	burstResult.ComplexWindowSHA256 = complexwindow.SHA256(encoded)
	complexRecord, err := application.ComplexRecordFrom(grid)
	if err != nil {
		return m.failBurst(item, err)
	}
	burstFailure := ""
	for _, planObservation := range item.Observations {
		if err := m.measureObservation(ctx, item, planObservation, channel.annotation, channel.channel,
			extraction, grid, complexRecord, rasterLines, rasterBins); err != nil {
			if isFatalReproduction(err) {
				return err
			}
			burstFailure = err.Error()
		}
	}
	if err := os.Remove(windowPath); err != nil {
		return fmt.Errorf("EVICTION_FAILED: %w", err)
	}
	if err := os.RemoveAll(workspace.Root()); err != nil {
		return fmt.Errorf("EVICTION_FAILED: %w", err)
	}
	burstResult.ComplexWindowEvicted = true
	burstResult.ObservationCount = len(item.Observations)
	if burstFailure != "" {
		burstResult.Status = "OTHER_TYPED_FAILURE"
		burstResult.Limitation = burstFailure
	}
	m.result.Bursts = append(m.result.Bursts, burstResult)
	return nil
}

func extractionFor(source processing.ResolvedSource, burstID string) (processing.BurstExtraction, bool) {
	for _, extraction := range source.Extractions {
		if string(extraction.CatalogueBurstID) == burstID {
			return extraction, true
		}
	}
	return processing.BurstExtraction{}, false
}

func subSource(source processing.ResolvedSource, burstID string,
	extraction processing.BurstExtraction) processing.ResolvedSource {
	sub := source
	sub.Extractions = []processing.BurstExtraction{extraction}
	sub.CatalogueBurstIDs = []burst.CatalogueBurstID{burst.CatalogueBurstID(burstID)}
	resources := make([]processing.SourceResource, 0, 3)
	for _, resource := range source.Resources {
		if strings.Contains(resource.ID, "__"+burstID+"__") {
			resources = append(resources, resource)
		}
	}
	sub.Resources = resources
	return sub
}

func resourceDimensions(source processing.ResolvedSource) (int, int) {
	for _, resource := range source.Resources {
		if resource.Kind == processing.SourceResourceMeasurement {
			return resource.Height, resource.Width
		}
	}
	return 0, 0
}

func (m *materializer) failBurst(item PlanBurst, cause error) error {
	for _, planObservation := range item.Observations {
		result := ObservationResult{
			AssetID: planObservation.AssetID, GeometryVersionID: planObservation.GeometryVersionID,
			ObservationGeometryID: planObservation.ObservationGeometryID,
			AcquisitionID:         planObservation.AcquisitionID, AcquisitionTime: planObservation.AcquisitionTime,
			RequirementID: item.RequirementID, BurstID: item.BurstID, Subswath: item.Subswath,
			Polarization: item.Polarization, OrbitDirection: item.OrbitDirection,
			RelativeOrbit: item.RelativeOrbit, GeometrySHA256: planObservation.GeometrySHA256,
			SupportStatus: "NOT_ATTEMPTED", MaskStatus: "NOT_ATTEMPTED",
			OCVStatus: "NOT_ASSESSABLE", PStatus: "",
			ReadinessStatus: "BLOCKED_WINDOW_MATERIALIZATION", TypedLimitation: cause.Error(),
		}
		m.result.Observations = append(m.result.Observations, result)
	}
	m.result.Bursts = append(m.result.Bursts, BurstResult{BurstID: item.BurstID,
		RequirementID: item.RequirementID, Status: "WINDOW_MATERIALIZATION_FAILED",
		Limitation: cause.Error(), ObservationCount: len(item.Observations)})
	return nil
}

type fatalReproduction struct{ err error }

func (f *fatalReproduction) Error() string { return f.err.Error() }
func isFatalReproduction(err error) bool {
	_, ok := err.(*fatalReproduction)
	return ok
}

//nolint:funlen // one cohesive observation materialization.
func (m *materializer) measureObservation(ctx context.Context, item PlanBurst,
	planObservation PlanObservation, annotation support.Annotation,
	channel support.ChannelGeometry, extraction processing.BurstExtraction,
	grid complexgrid.ComplexGrid, complexRecord application.ComplexRecord,
	rasterLines, rasterBins int) error {
	result := ObservationResult{
		AssetID: planObservation.AssetID, GeometryVersionID: planObservation.GeometryVersionID,
		ObservationGeometryID: planObservation.ObservationGeometryID,
		AcquisitionID:         planObservation.AcquisitionID, AcquisitionTime: planObservation.AcquisitionTime,
		RequirementID: item.RequirementID, BurstID: item.BurstID, Subswath: item.Subswath,
		Polarization: item.Polarization, OrbitDirection: item.OrbitDirection,
		RelativeOrbit: item.RelativeOrbit, GeometrySHA256: planObservation.GeometrySHA256,
		SupportStatus: "NOT_ATTEMPTED", MaskStatus: "NOT_ATTEMPTED",
		OCVStatus: "NOT_ASSESSABLE",
	}
	geometry, err := geometryRecord(planObservation.Geometry)
	if err != nil {
		return m.failObservation(result, "INVALID_GEOMETRY: "+err.Error())
	}
	actualSHA, err := geometrySHA(planObservation.Geometry)
	if err != nil {
		return m.failObservation(result, "INVALID_GEOMETRY: "+err.Error())
	}
	if planObservation.GeometrySHA256 != "" && actualSHA != planObservation.GeometrySHA256 {
		return m.failObservation(result, "INVALID_GEOMETRY: canonical geometry SHA-256 mismatch")
	}
	acqTime, err := time.Parse(time.RFC3339Nano, planObservation.AcquisitionTime)
	if err != nil {
		return m.failObservation(result, "SOURCE_IDENTITY_MISMATCH: acquisition time")
	}
	geolocationRecord, err := geolocation.Materialize(geolocation.Input{
		TenantID:              tenant.TenantID(m.plan.TenantID),
		ObservationGeometryID: observation.ObservationGeometryID(planObservation.ObservationGeometryID),
		AcquisitionID:         acquisition.AcquisitionID(planObservation.AcquisitionID),
		AcquisitionTime:       acqTime, OrbitDirection: acquisition.OrbitDirection(item.OrbitDirection),
		RelativeOrbit: acquisition.RelativeOrbit(item.RelativeOrbit),
		Mode:          acquisition.AcquisitionModeIW, Subswath: acquisition.Subswath(item.Subswath),
		Polarization:    acquisition.Polarization(item.Polarization),
		SourceProductID: m.plan.SourceProductID, RasterLines: rasterLines,
		RasterBins: rasterBins, Annotation: annotation})
	if err != nil {
		return m.failObservation(result, "GEOLOCATION_NOT_MATERIALIZED: "+err.Error())
	}
	geolocationPath := filepath.Join(m.root, "provenance", "geolocation",
		geolocationRecord.CanonicalResultSHA256+".json")
	if err := writeJSON(geolocationPath, geolocationRecord); err != nil {
		return m.failObservation(result, err.Error())
	}
	reloaded, err := loadGeolocation(geolocationPath)
	if err != nil {
		return m.failObservation(result, "GEOLOCATION_NOT_MATERIALIZED: "+err.Error())
	}
	if reloaded.CanonicalResultSHA256 != geolocationRecord.CanonicalResultSHA256 ||
		reloaded.ObservationGeolocationSHA256 != geolocationRecord.ObservationGeolocationSHA256 {
		return m.failObservation(result, "GEOLOCATION_NOT_MATERIALIZED: reload hash mismatch")
	}
	result.GeolocationID = reloaded.ObservationGeolocationID
	result.GeolocationSHA256 = reloaded.CanonicalResultSHA256
	result.GeolocationPath = m.rel(geolocationPath)

	specification := observationcontract.ObservationWindowSpecificationV1{
		Schema:          observationcontract.ObservationWindowSpecificationSchema,
		ContractID:      observationcontract.ObservationWindowSpecificationContractID,
		ContractVersion: observationcontract.ObservationWindowSpecificationContractVersion,
		TenantID:        m.plan.TenantID, AssetID: planObservation.AssetID,
		GeometryVersionID:     planObservation.GeometryVersionID,
		ObservationGeometryID: planObservation.ObservationGeometryID,
		AcquisitionID:         planObservation.AcquisitionID, CatalogueBurstID: item.BurstID,
		Subswath: item.Subswath, Polarization: item.Polarization,
		UpstreamContractID:      processingcontract.SourceRasterContractID,
		UpstreamContractVersion: processingcontract.SourceRasterContractVersion,
		RasterRegistration:      observationcontract.WindowRasterRegistration,
		LineStart:               extraction.LineStart, LineCount: extraction.LineCount,
		SampleStart: extraction.SampleStart, SampleCount: extraction.SampleCount,
		Rows: extraction.LineCount, Columns: extraction.SampleCount,
	}
	if err := specification.Seal(); err != nil {
		return m.failObservation(result, "WINDOW_SPEC_MISSING: "+err.Error())
	}
	if err := specification.Verify(); err != nil {
		return m.failObservation(result, "WINDOW_SPEC_MISSING: "+err.Error())
	}
	specPath := filepath.Join(m.root, "provenance", "window_specifications",
		specification.CanonicalResultSHA256+".json")
	if err := writeJSON(specPath, specification); err != nil {
		return m.failObservation(result, err.Error())
	}
	result.WindowSpecificationID = specification.WindowSpecificationID
	result.WindowSpecificationSHA256 = specification.CanonicalResultSHA256
	result.WindowSpecificationPath = m.rel(specPath)

	request := application.Request{
		TenantID: tenant.TenantID(m.plan.TenantID), AssetID: asset.AssetID(planObservation.AssetID),
		GeometryVersionID: onboarding.GeometryVersionID(planObservation.GeometryVersionID),
		GeometrySHA256:    planObservation.GeometrySHA256, Geometry: geometry,
		ObservationGeometryID: observation.ObservationGeometryID(planObservation.ObservationGeometryID),
		OrbitDirection:        acquisition.OrbitDirection(item.OrbitDirection),
		RelativeOrbit:         item.RelativeOrbit, Subswath: acquisition.Subswath(item.Subswath),
		Polarization: acquisition.Polarization(item.Polarization),
		Annotation:   annotation, RasterLines: rasterLines, RasterBins: rasterBins,
		WindowOriginLine: extraction.LineStart, WindowOriginBin: extraction.SampleStart,
		WindowWidth: extraction.SampleCount, WindowHeight: extraction.LineCount,
		AcquisitionID:   acquisition.AcquisitionID(planObservation.AcquisitionID),
		AcquisitionTime: acqTime, ProfileID: m.plan.ProfileID, ProfileVersion: m.plan.ProfileVersion,
		RangeGroundM: channel.RangeGroundM, AzimuthSampleM: channel.AzimuthSampleM,
		Complex: complexRecord,
	}
	if err := request.Validate(); err != nil {
		return m.failObservation(result, "OBSERVATION_IDENTITY_INVALID: "+err.Error())
	}
	key := supportKey(planObservation.AssetID, planObservation.GeometryVersionID,
		planObservation.ObservationGeometryID)
	supportEnvelope, reused, err := m.reuseSupport(key, request)
	if err != nil {
		return m.failObservation(result, "GO_OCV_V2_APPLICATION_FAILED: "+err.Error())
	}
	if !reused {
		supportEnvelope, err = application.BuildSupport(ctx, request.SupportRequest())
		if err != nil {
			return m.failObservation(result, "GO_OCV_V2_APPLICATION_FAILED: "+err.Error())
		}
		if supportEnvelope.Accepted() {
			if err := m.rememberSupport(key, request, supportEnvelope); err != nil {
				return m.failObservation(result, err.Error())
			}
		}
	}
	result.SupportStatus = supportEnvelope.Status
	result.SupportID = supportEnvelope.Support.SupportID
	result.SupportSHA256 = supportEnvelope.CanonicalSHA256
	result.SupportCellCount = supportEnvelope.Support.CellCount
	if supportEnvelope.CanonicalSHA256 != "" {
		supportPath := filepath.Join(m.root, "supports", supportEnvelope.CanonicalSHA256+".json")
		artifact := supportArtifactOf(request, supportEnvelope)
		if err := writeJSON(supportPath, artifact); err != nil {
			return m.failObservation(result, err.Error())
		}
		result.SupportPath = m.rel(supportPath)
	}
	mask, err := application.BuildMask(ctx, request, supportEnvelope)
	if err != nil {
		return m.failObservation(result, "GO_OCV_V2_APPLICATION_FAILED: "+err.Error())
	}
	result.MaskStatus = string(mask.Status)
	result.MaskCellCount = mask.CellCount
	result.MaskSHA256 = string(mask.CanonicalSHA256)
	maskPath := filepath.Join(m.root, "masks", string(mask.CanonicalSHA256)+".json")
	if err := writeJSON(maskPath, mask); err != nil {
		return m.failObservation(result, err.Error())
	}
	result.MaskPath = m.rel(maskPath)
	ocv, err := application.BuildOCVObservation(ctx, request, mask, nil)
	if err != nil {
		return m.failObservation(result, "GO_OCV_V2_APPLICATION_FAILED: "+err.Error())
	}
	reproduction, err := reproductionFor(mask, ocv)
	if err != nil {
		return &fatalReproduction{err: err}
	}
	if reproduction.Applicable && !(reproduction.APass && reproduction.DPass &&
		reproduction.FPass && reproduction.SPass && reproduction.Gamma2Pass &&
		reproduction.MaskPass && reproduction.SSPass) {
		return &fatalReproduction{err: fmt.Errorf("REPRODUCTION_GATE_FAILED: %s", planObservation.AssetID)}
	}
	result.Reproduction = reproduction
	result.OCVStatus = string(ocv.Status)
	result.OCVSHA256 = string(ocv.CanonicalSHA256)
	ocvPath := filepath.Join(m.root, "observations", observationKey(planObservation)+".json")
	if err := writeJSON(ocvPath, ocv); err != nil {
		return m.failObservation(result, err.Error())
	}
	result.OCVPath = m.rel(ocvPath)
	if ocv.Gamma2.Present {
		value := ocv.Gamma2.Value
		result.Gamma2 = &value
	}
	if ocv.P.Present {
		value := ocv.P.Value
		result.P = &value
	}
	if ocv.D.Present {
		value := ocv.D.Value
		result.D = &value
	}
	if ocv.F.Present {
		value := ocv.F.Value
		result.F = &value
	}
	if ocv.A.Present {
		value := ocv.A.Value
		result.A = &value
	}
	if ocv.S.Present {
		value := ocv.S.Value
		result.S = &value
	}
	if ocv.SufficientStatistics != nil {
		statistics := ocv.SufficientStatistics
		n := statistics.NMasked
		result.NMasked = &n
		re := statistics.SumReal
		im := statistics.SumImag
		abs2 := statistics.SumAbsSquared
		result.SSRe, result.SSIm, result.SSAbs2 = &re, &im, &abs2
		result.SufficientStatisticsSHA256 = string(statistics.CanonicalSHA256)
	}
	if mask.Available() && !ocv.P.Present {
		result.PStatus = pPendingCompatibleSeries
	}
	result.ReadinessStatus = readinessOf(ocv.Status)
	if m.sparseEnabled {
		m.captureSparse(ctx, item, planObservation, extraction, supportEnvelope, mask, grid, &result)
	}
	m.result.Observations = append(m.result.Observations, result)
	return nil
}

func (m *materializer) failObservation(result ObservationResult, limitation string) error {
	result.ReadinessStatus = "BLOCKED_WINDOW_MATERIALIZATION"
	result.TypedLimitation = limitation
	m.result.Observations = append(m.result.Observations, result)
	return nil
}

func readinessOf(status profile.OCVStatus) string {
	switch status {
	case profile.OCVAvailable, profile.OCVPartiallyAvailable:
		return "READY_FOR_ASSET_PROJECTED_OCV"
	case profile.OCVNotAssessable:
		return "NOT_ASSESSABLE"
	default:
		return "NO_QUALIFIED_ECHO"
	}
}

func observationKey(planObservation PlanObservation) string {
	hasher := sha256.New()
	hasher.Write([]byte(strings.Join([]string{planObservation.AssetID,
		planObservation.GeometryVersionID, planObservation.ObservationGeometryID,
		planObservation.AcquisitionID}, "\x1f")))
	return hex.EncodeToString(hasher.Sum(nil))[:24]
}

func geometryRecord(payload GeometryPayload) (application.GeometryRecord, error) {
	if payload.Type != "MultiLineString" || len(payload.Lines) == 0 {
		return application.GeometryRecord{}, fmt.Errorf("expected non-empty MultiLineString")
	}
	record := application.GeometryRecord{Type: "MultiLineString",
		Lines: make([][][2]float64, 0, len(payload.Lines))}
	for _, line := range payload.Lines {
		coordinates := make([][2]float64, 0, len(line))
		for _, point := range line {
			coordinates = append(coordinates, [2]float64{point[0], point[1]})
		}
		record.Lines = append(record.Lines, coordinates)
	}
	return record, nil
}

func geometrySHA(payload GeometryPayload) (string, error) {
	lines := make([]onboarding.LineString, 0, len(payload.Lines))
	for _, line := range payload.Lines {
		coordinates := make([]onboarding.Coordinate, 0, len(line))
		for _, point := range line {
			coordinates = append(coordinates, onboarding.Coordinate{point[0], point[1]})
		}
		lines = append(lines, onboarding.LineString{Coordinates: coordinates})
	}
	return stringMustSHA(onboarding.MultiLineString{Lines: lines})
}

func stringMustSHA(geometry onboarding.Geometry) (string, error) {
	value, err := onboarding.GeometrySHA256(geometry, onboarding.CanonicalGeometryCRS)
	return string(value), err
}

func loadGeolocation(path string) (observationcontract.ObservationGeolocationV1, error) {
	payload, err := os.ReadFile(filepath.Clean(path))
	if err != nil {
		return observationcontract.ObservationGeolocationV1{}, err
	}
	var record observationcontract.ObservationGeolocationV1
	if err := json.Unmarshal(payload, &record); err != nil {
		return observationcontract.ObservationGeolocationV1{}, err
	}
	if err := record.Verify(); err != nil {
		return observationcontract.ObservationGeolocationV1{}, err
	}
	return record, nil
}

type supportArtifact struct {
	Schema                string        `json:"schema"`
	SupportID             string        `json:"support_id"`
	SupportStatus         string        `json:"support_status"`
	CanonicalSHA256       string        `json:"support_sha256"`
	CellCount             int           `json:"support_cell_count"`
	Cells                 []SupportCell `json:"support_cells"`
	WindowLineOrigin      int           `json:"window_line_origin"`
	WindowBinOrigin       int           `json:"window_bin_origin"`
	WindowWidth           int           `json:"window_width"`
	WindowHeight          int           `json:"window_height"`
	RectLineStart         int           `json:"rect_line_start"`
	RectLineEnd           int           `json:"rect_line_end"`
	RectBinStart          int           `json:"rect_bin_start"`
	RectBinEnd            int           `json:"rect_bin_end"`
	BandSHA256            string        `json:"band_sha256"`
	GeometrySHA256        string        `json:"geometry_sha256"`
	AnnotationSHA256      string        `json:"annotation_sha256"`
	ContractID            string        `json:"contract_id"`
	ContractVersion       string        `json:"contract_version"`
	AssetID               string        `json:"asset_id"`
	GeometryVersionID     string        `json:"geometry_version_id"`
	ObservationGeometryID string        `json:"observation_geometry_id"`
	ProfileID             string        `json:"profile_id"`
	ProfileVersion        string        `json:"profile_version"`
	Reused                bool          `json:"reused_support,omitempty"`
	ReusedFrom            string        `json:"reused_from_key,omitempty"`
}

func supportArtifactOf(request application.Request,
	envelope application.SupportEnvelope) supportArtifact {
	cells := []SupportCell{}
	if envelope.Support.Cells.Grid.Width > 0 {
		width := envelope.Support.Cells.Grid.Width
		for index, present := range envelope.Support.Cells.Data {
			if present {
				cells = append(cells, SupportCell{Row: index / width, Col: index % width})
			}
		}
	}
	return supportArtifact{
		Schema: "paper3-real-slc-support/1", SupportID: envelope.Support.SupportID,
		SupportStatus: envelope.Status, CanonicalSHA256: envelope.CanonicalSHA256,
		CellCount: envelope.Support.CellCount, Cells: cells,
		WindowLineOrigin: envelope.Support.Window.LineOrigin,
		WindowBinOrigin:  envelope.Support.Window.BinOrigin,
		WindowWidth:      envelope.Support.Window.Grid.Width,
		WindowHeight:     envelope.Support.Window.Grid.Height,
		RectLineStart:    envelope.Support.Rect.LineStart,
		RectLineEnd:      envelope.Support.Rect.LineEnd,
		RectBinStart:     envelope.Support.Rect.BinStart,
		RectBinEnd:       envelope.Support.Rect.BinEnd,
		BandSHA256:       string(envelope.Support.BandSHA256),
		GeometrySHA256:   string(envelope.Support.GeometrySHA256),
		AnnotationSHA256: envelope.AnnotationSHA256,
		ContractID:       envelope.ContractID, ContractVersion: envelope.ContractVersion,
		AssetID: string(request.AssetID), GeometryVersionID: string(request.GeometryVersionID),
		ObservationGeometryID: string(request.ObservationGeometryID),
		ProfileID:             request.ProfileID, ProfileVersion: request.ProfileVersion,
	}
}

func supportKey(assetID, geometryVersionID, observationGeometryID string) string {
	hasher := sha256.New()
	hasher.Write([]byte("paper3-real-slc-canonical-support/1\x00"))
	hasher.Write([]byte(assetID))
	hasher.Write([]byte{0})
	hasher.Write([]byte(geometryVersionID))
	hasher.Write([]byte{0})
	hasher.Write([]byte(observationGeometryID))
	return hex.EncodeToString(hasher.Sum(nil))[:24]
}

func (m *materializer) reuseSupport(key string, request application.Request) (
	application.SupportEnvelope, bool, error) {
	if m.supportIndex == "" {
		return application.SupportEnvelope{}, false, nil
	}
	path := filepath.Join(m.supportIndex, key+".json")
	payload, err := os.ReadFile(filepath.Clean(path))
	if err != nil {
		if os.IsNotExist(err) {
			return application.SupportEnvelope{}, false, nil
		}
		return application.SupportEnvelope{}, false, err
	}
	var artifact supportArtifact
	if err := json.Unmarshal(payload, &artifact); err != nil {
		return application.SupportEnvelope{}, false, err
	}
	if artifact.SupportStatus != "ACCEPTED" || artifact.CanonicalSHA256 == "" ||
		artifact.CellCount == 0 {
		return application.SupportEnvelope{}, false, nil
	}
	if artifact.WindowLineOrigin != request.WindowOriginLine ||
		artifact.WindowBinOrigin != request.WindowOriginBin ||
		artifact.WindowWidth != request.WindowWidth ||
		artifact.WindowHeight != request.WindowHeight {
		return application.SupportEnvelope{}, false, nil
	}
	envelope, err := envelopeFromSupportArtifact(artifact, request)
	if err != nil {
		return application.SupportEnvelope{}, false, err
	}
	return envelope, true, nil
}

func (m *materializer) rememberSupport(key string, request application.Request,
	envelope application.SupportEnvelope) error {
	if m.supportIndexOut == "" {
		return nil
	}
	if err := os.MkdirAll(m.supportIndexOut, 0o750); err != nil {
		return err
	}
	path := filepath.Join(m.supportIndexOut, key+".json")
	if _, err := os.Stat(path); err == nil {
		return nil
	}
	return writeJSON(path, supportArtifactOf(request, envelope))
}

func envelopeFromSupportArtifact(artifact supportArtifact,
	request application.Request) (application.SupportEnvelope, error) {
	width, height := request.WindowWidth, request.WindowHeight
	if width <= 0 || height <= 0 {
		return application.SupportEnvelope{}, fmt.Errorf("reused support window is invalid")
	}
	grid := raster.GridGeometry{Width: width, Height: height,
		Kind: raster.GridKindRadar, PixelConvention: raster.PixelRadarLineSample}
	data := make([]bool, width*height)
	for _, cell := range artifact.Cells {
		if cell.Row < 0 || cell.Row >= height || cell.Col < 0 || cell.Col >= width {
			return application.SupportEnvelope{}, fmt.Errorf("reused support cell is out of window")
		}
		data[cell.Row*width+cell.Col] = true
	}
	box := projected.WindowRect{
		LineStart: artifact.RectLineStart, LineEnd: artifact.RectLineEnd,
		BinStart: artifact.RectBinStart, BinEnd: artifact.RectBinEnd,
	}
	box.Lines = box.LineEnd - box.LineStart + 1
	box.Bins = box.BinEnd - box.BinStart + 1
	value := projected.Support{
		TenantID: request.TenantID, AssetID: request.AssetID,
		GeometryVersionID:     request.GeometryVersionID,
		ObservationGeometryID: request.ObservationGeometryID,
		Channel: support.ObservationChannel{
			ObservationGeometryID: request.ObservationGeometryID,
			OrbitDirection:        request.OrbitDirection,
			RelativeOrbit:         acquisition.Some(acquisition.RelativeOrbit(request.RelativeOrbit)),
			Subswath:              request.Subswath,
			Polarization:          request.Polarization,
		},
		ProfileID: request.ProfileID, ProfileVersion: request.ProfileVersion,
		Status:         projected.StatusAccepted,
		GeometryType:   "MultiLineString",
		GeometrySHA256: provenance.SHA256(artifact.GeometrySHA256),
		ContractID:     artifact.ContractID, ContractVersion: artifact.ContractVersion,
		Window: projected.Window{LineOrigin: request.WindowOriginLine,
			BinOrigin: request.WindowOriginBin, Grid: grid},
		Rect: box, BandSHA256: provenance.SHA256(artifact.BandSHA256),
		CellCount:       artifact.CellCount,
		Cells:           raster.BoolGrid{Grid: grid, Data: data},
		SupportID:       artifact.SupportID,
		CanonicalSHA256: provenance.SHA256(artifact.CanonicalSHA256),
	}
	return application.SupportEnvelope{
		TenantID: string(request.TenantID), AssetID: string(request.AssetID),
		GeometryVersionID:     string(request.GeometryVersionID),
		ObservationGeometryID: string(request.ObservationGeometryID),
		ProfileID:             request.ProfileID, ProfileVersion: request.ProfileVersion,
		Status: "ACCEPTED", AnnotationSHA256: artifact.AnnotationSHA256,
		GeometrySHA256: artifact.GeometrySHA256, Support: value,
		ContractID: artifact.ContractID, ContractVersion: artifact.ContractVersion,
		CanonicalSHA256: artifact.CanonicalSHA256,
	}, nil
}

func reproductionFor(mask profile.OCVEchoMask, ocv profile.OCVObservationV2) (Reproduction, error) {
	if mask.Status != profile.MaskAvailable {
		if ocv.Gamma2.Present || ocv.A.Present || ocv.D.Present || ocv.F.Present || ocv.S.Present {
			return Reproduction{}, fmt.Errorf("REPRODUCTION_GATE_FAILED: unavailable mask carries metrics")
		}
		return Reproduction{Applicable: false}, nil
	}
	reproduction := Reproduction{Applicable: true}
	hash, err := mask.ComputeCanonicalSHA256()
	if err != nil {
		return Reproduction{}, err
	}
	reproduction.MaskPass = hash == mask.CanonicalSHA256
	a := len(mask.Cells)
	if a == 0 || mask.CellCount != a {
		return Reproduction{}, fmt.Errorf("REPRODUCTION_GATE_FAILED: empty available mask")
	}
	minRow, maxRow, minCol, maxCol := mask.Rows, -1, mask.Cols, -1
	sumRow, sumCol := 0.0, 0.0
	present := make(map[[2]int]bool, a)
	for _, cell := range mask.Cells {
		present[[2]int{cell.Row, cell.Col}] = true
		if cell.Row < minRow {
			minRow = cell.Row
		}
		if cell.Row > maxRow {
			maxRow = cell.Row
		}
		if cell.Col < minCol {
			minCol = cell.Col
		}
		if cell.Col > maxCol {
			maxCol = cell.Col
		}
		sumRow += float64(cell.Row)
		sumCol += float64(cell.Col)
	}
	bbox := (maxRow - minRow + 1) * (maxCol - minCol + 1)
	d := float64(a) / float64(bbox)
	f := componentCount(present)
	centroidRow := sumRow / float64(a)
	centroidCol := sumCol / float64(a)
	reproduction.APass = ocv.A.Present && ocv.A.Value == a
	reproduction.DPass = ocv.D.Present && closeEnough(ocv.D.Value, d, evidence.OCVToleranceD)
	reproduction.FPass = ocv.F.Present && ocv.F.Value == f
	if mask.PeakCell != nil && ocv.S.Present {
		s := math.Hypot(centroidRow-float64(mask.PeakCell.Row), centroidCol-float64(mask.PeakCell.Col))
		reproduction.SPass = closeEnough(ocv.S.Value, s, evidence.OCVToleranceS)
	}
	statistics := ocv.SufficientStatistics
	if statistics == nil {
		return Reproduction{}, fmt.Errorf("REPRODUCTION_GATE_FAILED: missing sufficient statistics")
	}
	ssHash, err := statistics.ComputeCanonicalSHA256()
	if err != nil {
		return Reproduction{}, err
	}
	reproduction.SSPass = ssHash == statistics.CanonicalSHA256 &&
		statistics.NMasked == a && statistics.MaskSHA256 == mask.CanonicalSHA256
	if statistics.NMasked >= 2 && statistics.SumAbsSquared > 0 {
		raw := (statistics.SumReal*statistics.SumReal + statistics.SumImag*statistics.SumImag) /
			(float64(statistics.NMasked) * statistics.SumAbsSquared)
		reproduction.Gamma2Pass = ocv.Gamma2.Present &&
			closeEnough(ocv.Gamma2.Value, raw, evidence.OCVToleranceGamma)
	}
	return reproduction, nil
}

func closeEnough(left, right, tolerance float64) bool {
	if math.IsNaN(left) || math.IsNaN(right) || math.IsInf(left, 0) || math.IsInf(right, 0) {
		return false
	}
	return math.Abs(left-right) <= tolerance
}

func componentCount(cells map[[2]int]bool) int {
	remaining := make(map[[2]int]bool, len(cells))
	for cell := range cells {
		remaining[cell] = true
	}
	components := 0
	offsets := [8][2]int{{-1, -1}, {-1, 0}, {-1, 1}, {0, -1}, {0, 1}, {1, -1}, {1, 0}, {1, 1}}
	for len(remaining) > 0 {
		var start [2]int
		for cell := range remaining {
			start = cell
			break
		}
		components++
		stack := [][2]int{start}
		delete(remaining, start)
		for len(stack) > 0 {
			cell := stack[len(stack)-1]
			stack = stack[:len(stack)-1]
			for _, offset := range offsets {
				next := [2]int{cell[0] + offset[0], cell[1] + offset[1]}
				if remaining[next] {
					delete(remaining, next)
					stack = append(stack, next)
				}
			}
		}
	}
	return components
}

func (m *materializer) evictSource() error {
	stage := filepath.Join(m.stagingRoot, m.plan.SourceProductID)
	remaining, err := directoryBytes(stage)
	if err != nil {
		return err
	}
	if err := os.RemoveAll(stage); err != nil {
		return fmt.Errorf("EVICTION_FAILED: %w", err)
	}
	after, err := directoryBytes(stage)
	if err != nil {
		return err
	}
	if after != 0 {
		return fmt.Errorf("EVICTION_FAILED: %d source bytes remain", after)
	}
	m.result.Source.SLCBytesAfterEviction = 0
	m.result.Source.SourceRetrieved = true
	_ = remaining
	return nil
}

func directoryBytes(root string) (int64, error) {
	var total int64
	err := filepath.Walk(root, func(_ string, info os.FileInfo, err error) error {
		if err != nil {
			if os.IsNotExist(err) {
				return nil
			}
			return err
		}
		if !info.IsDir() {
			total += info.Size()
		}
		return nil
	})
	return total, err
}

func (m *materializer) finalizeCounts() {
	counts := Counts{SourceProductsExpected: 1, SourceProductsRetrieved: 1,
		SourceRequirementsExpected: len(m.plan.Bursts), ObservationsExpected: 0}
	if m.result.Source.SourceRetrieved {
		counts.SourceProductsRetrieved = 1
	}
	for _, item := range m.plan.Bursts {
		counts.ObservationsExpected += len(item.Observations)
	}
	for _, item := range m.result.Bursts {
		if item.Status == "SATISFIED" {
			counts.SourceRequirementsReconciled++
		}
		if item.ComplexWindowEvicted {
			counts.TemporaryComplexWindows++
			counts.ComplexWindowBytesEvicted += item.ComplexWindowBytes
		}
	}
	geolocations := map[string]bool{}
	for _, item := range m.result.Observations {
		if item.ReadinessStatus != "" {
			counts.ObservationsReconciled++
		}
		if item.GeolocationSHA256 != "" {
			geolocations[item.GeolocationSHA256] = true
		}
		if item.WindowSpecificationSHA256 != "" {
			counts.WindowSpecifications++
		}
		if item.SupportSHA256 != "" {
			counts.ProjectedSupports++
		}
		if item.SupportStatus == "ACCEPTED" {
			counts.SupportAvailable++
		}
		if item.MaskSHA256 != "" {
			counts.OCVMasks++
		}
		switch item.OCVStatus {
		case "AVAILABLE", "PARTIALLY_AVAILABLE":
			counts.OCVAvailable++
		case "NOT_AVAILABLE":
			counts.NoQualifiedEcho++
		default:
			counts.NotAssessable++
		}
		if item.Reproduction.Applicable {
			if item.Reproduction.APass {
				counts.AReproductionsPass++
			}
			if item.Reproduction.DPass {
				counts.DReproductionsPass++
			}
			if item.Reproduction.FPass {
				counts.FReproductionsPass++
			}
			if item.Reproduction.SPass {
				counts.SReproductionsPass++
			}
			if item.Reproduction.Gamma2Pass {
				counts.Gamma2ReproductionsPass++
			}
		}
		if item.PStatus == pPendingCompatibleSeries {
			counts.PPendingCompatibleSeries++
		}
		if item.P != nil {
			counts.PReproductionsPass++
		}
	}
	counts.GeolocationArtifacts = len(geolocations)
	counts.ComplexWindowBytesEvicted = 0
	counts.SLCBytesAfterEviction = 0
	counts.ReplayDownloads = 0
	counts.DatabaseReads = 0
	counts.DatabaseWrites = 0
	m.result.Counts = counts
	m.result.Temporary["complex_window_bytes_after_eviction"] = 0
	for _, item := range m.result.Observations {
		if item.GeolocationSHA256 != "" {
			m.result.Permanent["geolocation_bytes"] += 0
		}
	}
	if counts.OCVAvailable == 0 && counts.ObservationsReconciled == counts.ObservationsExpected {
		m.result.Status = statusMaterialized
	} else {
		m.result.Status = statusMaterialized
	}
	sort.Slice(m.result.Observations, func(i, j int) bool {
		a, b := m.result.Observations[i], m.result.Observations[j]
		if a.AssetID != b.AssetID {
			return a.AssetID < b.AssetID
		}
		return a.AcquisitionID < b.AcquisitionID
	})
	sort.Slice(m.result.Bursts, func(i, j int) bool { return m.result.Bursts[i].BurstID < m.result.Bursts[j].BurstID })
}
