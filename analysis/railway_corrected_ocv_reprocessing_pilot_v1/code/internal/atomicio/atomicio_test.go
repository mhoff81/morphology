package atomicio_test

import (
	"errors"
	"os"
	"path/filepath"
	"sync"
	"testing"

	"railwaysref/internal/atomicio"
)

func TestWriteAtomicReplaces(t *testing.T) {
	path := filepath.Join(t.TempDir(), "nested", "file.txt")
	if err := atomicio.WriteAtomic(path, []byte("one")); err != nil {
		t.Fatalf("write: %v", err)
	}
	if err := atomicio.WriteAtomic(path, []byte("two")); err != nil {
		t.Fatalf("overwrite: %v", err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	if string(data) != "two" {
		t.Fatalf("content %q", string(data))
	}
}

func TestWriteImmutableRejectsOverwrite(t *testing.T) {
	path := filepath.Join(t.TempDir(), "artifact.json")
	if err := atomicio.WriteImmutable(path, []byte("original")); err != nil {
		t.Fatalf("first write: %v", err)
	}
	err := atomicio.WriteImmutable(path, []byte("replacement"))
	if !errors.Is(err, atomicio.ErrExists) {
		t.Fatalf("expected ErrExists, got %v", err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	if string(data) != "original" {
		t.Fatalf("immutable artifact was overwritten: %q", string(data))
	}
}

func TestConcurrentImmutableWritesHaveOneWinner(t *testing.T) {
	path := filepath.Join(t.TempDir(), "race.json")
	var wait sync.WaitGroup
	var mutex sync.Mutex
	successes := 0
	for i := 0; i < 16; i++ {
		wait.Add(1)
		go func() {
			defer wait.Done()
			if err := atomicio.WriteImmutable(path, []byte("payload")); err == nil {
				mutex.Lock()
				successes++
				mutex.Unlock()
			}
		}()
	}
	wait.Wait()
	if successes != 1 {
		t.Fatalf("expected exactly one immutable winner, got %d", successes)
	}
}
