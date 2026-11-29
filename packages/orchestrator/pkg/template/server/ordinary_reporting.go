//go:build linux

package server

import (
	"github.com/e2b-dev/infra/packages/shared/pkg/memorybacking"
	"maps"
)

// Set before the balloon driver registers its reporting device. A sysfs change
// after registration need not update the device's already selected order.
func ordinaryReportingKernelArgs(args map[string]string, reporting bool) map[string]string {
	if !memorybacking.Ordinary() || !reporting {
		return args
	}
	result := maps.Clone(args)
	if result == nil {
		result = make(map[string]string)
	}
	result["page_reporting.page_reporting_order"] = "0"
	return result
}
