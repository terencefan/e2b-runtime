//go:build linux

package server

import (
	"github.com/stretchr/testify/require"
	"testing"
)

func TestOrdinaryReportingKernelArgs(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "")
	require.Nil(t, ordinaryReportingKernelArgs(nil, true), "legacy kernel command line unchanged")
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	require.Nil(t, ordinaryReportingKernelArgs(nil, false), "no reporting device means no override")
	input := map[string]string{"psi": "1", "page_reporting.page_reporting_order": "9"}
	got := ordinaryReportingKernelArgs(input, true)
	require.Equal(t, map[string]string{"psi": "1", "page_reporting.page_reporting_order": "0"}, got)
	require.Equal(t, "9", input["page_reporting.page_reporting_order"], "do not mutate shared flag data")
	require.Equal(t, "0", ordinaryReportingKernelArgs(nil, true)["page_reporting.page_reporting_order"])
}
