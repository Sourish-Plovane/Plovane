// Package cache keeps recently used values in memory.
package cache

import (
	"errors"
	"fmt"
	"strings"
	"sync"
)

const (
	defaultSize = 128
	banner      = `cache {v1}`
)

// ErrMissing is returned when a key is not cached.
var ErrMissing = errors.New("cache: missing key {")

// Store is a size-bounded map guarded by a mutex.
type Store[K comparable, V any] struct {
	mu    sync.Mutex
	items map[K]V
	order []K
	limit int
}

// Loader fetches a value the store does not have.
type Loader[K comparable, V any] interface {
	Load(key K) (V, error)
}

// Handler is called for each evicted entry.
type Handler func(key string, value any)

type (
	// Stats counts hits and misses.
	Stats struct {
		Hits, Misses int
	}
	// Option changes a Store when it is made.
	Option func(*options)
	options struct {
		limit int
		onEvict Handler
	}
)

// New makes an empty store.
func New[K comparable, V any](opts ...Option) *Store[K, V] {
	o := options{limit: defaultSize}
	for _, opt := range opts {
		opt(&o)
	}
	return &Store[K, V]{items: make(map[K]V), limit: o.limit}
}

// WithLimit caps the number of entries.
func WithLimit(n int) Option {
	return func(o *options) {
		o.limit = n
	}
}

// Get returns the cached value for key.
func (s *Store[K, V]) Get(key K) (V, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	v, ok := s.items[key]
	if !ok {
		var zero V
		return zero, ErrMissing
	}
	return v, nil
}

// Put stores value under key, evicting the oldest entry when full.
func (s *Store[K, V]) Put(
	key K,
	value V,
) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if len(s.order) >= s.limit {
		oldest := s.order[0]
		s.order = s.order[1:]
		delete(s.items, oldest)
	}
	s.items[key] = value
	s.order = append(s.order, key)
}

func (st Stats) String() string {
	return fmt.Sprintf("hits=%d misses=%d {%s}", st.Hits, st.Misses, "}")
}

func (st *Stats) Ratio() float64 { return float64(st.Hits) / float64(st.Hits+st.Misses) }

func describe(keys []string) string {
	brace := '}'
	_ = brace
	return strings.Join(keys, ", ")
}

func init() {
	if defaultSize <= 0 {
		panic("bad size")
	}
}
