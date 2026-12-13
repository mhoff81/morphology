package engine

import (
	"encoding/json"
	"errors"
	"fmt"

	"railwaysref/internal/canon"
	"railwaysref/internal/support"
)

// CheckpointContractVersion is the frozen checkpoint schema identity.
const CheckpointContractVersion = "railway-ocv-checkpoint/1"

// Checkpoint binds a job identity, source identity, contract version,
// annotation and geometry identity, output artifact hash, and completion
// status. Volatile timing is excluded from the checkpoint digest.
type Checkpoint struct {
	Schema                   string              `json:"schema"`
	JobID                    string              `json:"job_id"`
	Identity                 AcquisitionIdentity `json:"identity"`
	Series                   SeriesIdentity      `json:"series"`
	ContractVersion          string              `json:"contract_version"`
	AnnotationSHA256         string              `json:"annotation_sha256"`
	AnnotationGeometrySHA256 string              `json:"annotation_geometry_sha256"`
	AssetGeometryID          string              `json:"asset_geometry_id"`
	RegistrationID           string              `json:"registration_id"`
	ResultHash               string              `json:"result_hash"`
	SProfile                 string              `json:"s_profile"`
	SContractVersion         string              `json:"s_contract_version"`
	SReferenceGeometryID     string              `json:"s_reference_geometry_id"`
	SReferenceGeometrySHA256 string              `json:"s_reference_geometry_sha256"`
	CompletionStatus         TerminalState       `json:"completion_status"`
	SuppliedSupport          support.Identity    `json:"supplied_support"`
	Result                   AcquisitionResult   `json:"result"`
	CheckpointSHA256         string              `json:"checkpoint_sha256"`
}

func checkpointDigest(c Checkpoint) string {
	return canon.Digest(
		CheckpointContractVersion, c.Schema, c.JobID,
		c.Identity.AssetID, c.Identity.AcquisitionID, c.Identity.ChannelID,
		c.Identity.SourceProductID, c.Identity.ProcessingContractVersion,
		c.Series.AssetID, c.Series.ChannelID, c.Series.SeriesID,
		c.Series.PersistenceContractVersion, c.ContractVersion,
		c.AnnotationSHA256, c.AnnotationGeometrySHA256,
		c.AssetGeometryID, c.RegistrationID, c.ResultHash,
		c.SProfile, c.SContractVersion, c.SReferenceGeometryID,
		c.SReferenceGeometrySHA256,
		string(c.CompletionStatus), c.SuppliedSupport.SupportID,
		c.SuppliedSupport.SupportSHA256, c.SuppliedSupport.AnnotationSHA256,
		canon.Int(c.SuppliedSupport.WindowOriginLine),
		canon.Int(c.SuppliedSupport.WindowOriginBin),
		canon.Int(c.SuppliedSupport.WindowWidth),
		canon.Int(c.SuppliedSupport.WindowHeight))
}

// NewCheckpoint builds and seals a checkpoint for a terminal result.
func NewCheckpoint(spec AcquisitionSpec, result AcquisitionResult) Checkpoint {
	result.QueueWaitNS = 0
	result.Resumed = false
	checkpoint := Checkpoint{
		Schema:                   CheckpointContractVersion,
		JobID:                    spec.Identity.JobID(),
		Identity:                 spec.Identity,
		Series:                   spec.Series,
		ContractVersion:          spec.Identity.ProcessingContractVersion,
		AnnotationSHA256:         spec.ExpectedSupport.AnnotationSHA256,
		AnnotationGeometrySHA256: spec.ExpectedSupport.AnnotationGeometrySHA256,
		AssetGeometryID:          spec.AssetGeometryID,
		RegistrationID:           spec.RegistrationID,
		ResultHash:               result.ResultHash(),
		SProfile:                 spec.SProfile,
		SContractVersion:         result.S.ReferenceContractVersion,
		SReferenceGeometryID:     result.S.ReferenceGeometryID,
		SReferenceGeometrySHA256: result.S.ReferenceGeometrySHA256,
		CompletionStatus:         result.State,
		SuppliedSupport:          result.SuppliedSupport,
		Result:                   result,
	}
	checkpoint.CheckpointSHA256 = checkpointDigest(checkpoint)
	return checkpoint
}

// Verify checks the checkpoint self-hash and output artifact hash.
func (c Checkpoint) Verify() error {
	if c.Schema != CheckpointContractVersion {
		return fmt.Errorf("checkpoint schema %q is stale", c.Schema)
	}
	if c.CheckpointSHA256 != checkpointDigest(c) {
		return errors.New("checkpoint self-hash mismatch")
	}
	if c.ResultHash != c.Result.ResultHash() {
		return errors.New("checkpoint output artifact hash mismatch")
	}
	return nil
}

func marshalCheckpoint(checkpoint Checkpoint) ([]byte, error) {
	return json.MarshalIndent(checkpoint, "", "  ")
}

func unmarshalCheckpoint(data []byte) (Checkpoint, error) {
	var checkpoint Checkpoint
	if err := json.Unmarshal(data, &checkpoint); err != nil {
		return Checkpoint{}, fmt.Errorf("decode checkpoint: %w", err)
	}
	return checkpoint, nil
}
