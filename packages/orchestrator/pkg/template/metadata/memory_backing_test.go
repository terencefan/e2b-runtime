package metadata

import (
	"encoding/json"
	"testing"

	"github.com/stretchr/testify/require"
)

func TestMemoryBackingLegacyAndInvalidSnapshots(t *testing.T) {
	legacy := Template{Version: CurrentVersion}
	require.NoError(t, legacy.ValidateMemoryBacking(false))
	require.Error(t, legacy.ValidateMemoryBacking(true))
	require.Error(t, (Template{MemoryBacking: "invalid"}).ValidateMemoryBacking(false))
	require.Error(t, (Template{MemoryBacking: "invalid"}).ValidateMemoryBacking(true))
}

func TestMemoryBackingSurvivesSnapshotRewrites(t *testing.T) {
	base := (Template{Version: CurrentVersion}).WithMemoryBacking(false)
	for name, next := range map[string]Template{
		"pause":           base.SameVersionTemplate(TemplateMetadata{BuildID: "next"}),
		"new build":       base.NewVersionTemplate(TemplateMetadata{BuildID: "next"}),
		"prefetch export": base.WithPrefetch(&Prefetch{}),
	} {
		t.Run(name, func(t *testing.T) {
			data, err := json.Marshal(next)
			require.NoError(t, err)
			var decoded Template
			require.NoError(t, json.Unmarshal(data, &decoded))
			require.NoError(t, decoded.ValidateMemoryBacking(true))
			require.Error(t, decoded.ValidateMemoryBacking(false))
		})
	}
	// FROM-template cold boots produce a new backing; the old one is not inherited.
	require.Empty(t, base.BasedOn(FromTemplate{BuildID: "parent"}).MemoryBacking)
}

func TestLegacyDerivedOrdinaryBackingSurvivesDecoder(t *testing.T) {
	original := (Template{Version: DeprecatedVersion}).WithMemoryBacking(false)
	reader, err := serialize(original)
	require.NoError(t, err)
	decoded, err := deserialize(reader)
	require.NoError(t, err)
	require.NoError(t, decoded.ValidateMemoryBacking(true))
}

func TestLegacyHugepageMetadataVersionIsUnchanged(t *testing.T) {
	require.Equal(t, uint64(DeprecatedVersion), (Template{Version: DeprecatedVersion}).WithMemoryBacking(true).Version)
}
