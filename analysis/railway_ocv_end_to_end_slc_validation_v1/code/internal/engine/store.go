package engine

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"

	"railwaysref/internal/atomicio"
)

// Store abstracts atomic artifact and checkpoint persistence.
type Store interface {
	WriteImmutable(ctx context.Context, name string, data []byte) error
	ReadArtifact(ctx context.Context, name string) ([]byte, error)
	WriteCheckpoint(ctx context.Context, jobID string, data []byte) error
	ReadCheckpoint(ctx context.Context, jobID string) ([]byte, error)
}

// FileStore is the filesystem Store rooted at a private working directory.
type FileStore struct {
	Root string
}

// NewFileStore creates a filesystem store.
func NewFileStore(root string) *FileStore { return &FileStore{Root: root} }

func (s *FileStore) path(kind, name string) string {
	return filepath.Join(s.Root, kind, name)
}

// WriteImmutable atomically creates a completed artifact.
func (s *FileStore) WriteImmutable(ctx context.Context, name string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	return atomicio.WriteImmutable(s.path("artifacts", name), data)
}

// ReadArtifact reads a completed artifact.
func (s *FileStore) ReadArtifact(ctx context.Context, name string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	return os.ReadFile(s.path("artifacts", name))
}

// WriteCheckpoint atomically replaces a checkpoint.
func (s *FileStore) WriteCheckpoint(ctx context.Context, jobID string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	return atomicio.WriteAtomic(s.path("checkpoints", jobID+".json"), data)
}

// ReadCheckpoint reads a checkpoint, reporting a typed absence.
func (s *FileStore) ReadCheckpoint(ctx context.Context, jobID string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	data, err := os.ReadFile(s.path("checkpoints", jobID+".json"))
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil, ErrCheckpointAbsent
		}
		return nil, fmt.Errorf("read checkpoint %s: %w", jobID, err)
	}
	return data, nil
}

// ErrCheckpointAbsent signals that no checkpoint exists for a job.
var ErrCheckpointAbsent = errors.New("checkpoint absent")

// ErrArtifactExists signals that an immutable artifact already exists.
var ErrArtifactExists = atomicio.ErrExists
