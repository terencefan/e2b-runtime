//go:build linux

package sandbox

import (
	"github.com/stretchr/testify/require"
	"testing"
)

func TestOrdinaryReportingLeavesLegacyGuestsAlone(t *testing.T) {
	for _, cfg := range []Config{{HugePages: true, FreePageReporting: true}, {HugePages: false, FreePageReporting: false}} {
		s := &Sandbox{Metadata: &Metadata{Config: &cfg}}
		require.NoError(t, s.ConfigureOrdinaryPageReporting(t.Context()), "no envd client exists: legacy mode must not try guest configuration")
	}
}
