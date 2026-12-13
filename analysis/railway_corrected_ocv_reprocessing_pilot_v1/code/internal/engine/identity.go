package engine

import "railwaysref/internal/canon"

// AcquisitionIdentity is the deterministic identity of one acquisition job.
// It contains no volatile timestamps and no worker execution order.
type AcquisitionIdentity struct {
	AssetID                   string `json:"asset_id"`
	AcquisitionID             string `json:"acquisition_id"`
	ChannelID                 string `json:"channel_id"`
	SourceProductID           string `json:"source_product_id"`
	ProcessingContractVersion string `json:"processing_contract_version"`
}

// JobID returns the deterministic acquisition job identity.
func (a AcquisitionIdentity) JobID() string {
	return "acq-" + canon.Digest(
		a.AssetID, a.AcquisitionID, a.ChannelID,
		a.SourceProductID, a.ProcessingContractVersion)
}

// SeriesIdentity is the deterministic identity of one persistence job.
type SeriesIdentity struct {
	AssetID                    string `json:"asset_id"`
	ChannelID                  string `json:"channel_id"`
	SeriesID                   string `json:"series_id"`
	PersistenceContractVersion string `json:"persistence_contract_version"`
}

// JobID returns the deterministic persistence job identity.
func (s SeriesIdentity) JobID() string {
	return "pst-" + canon.Digest(
		s.AssetID, s.ChannelID, s.SeriesID,
		s.PersistenceContractVersion)
}

// Key groups acquisitions into one compatible series. The persistence
// contract version is part of the key so incompatible contract versions are
// never pooled into one P series.
func (s SeriesIdentity) Key() string {
	return s.AssetID + "\x1f" + s.ChannelID + "\x1f" + s.SeriesID + "\x1f" + s.PersistenceContractVersion
}
