// Package memorybacking defines an opt-in policy for a dedicated ordinary-page pool.
// Never mix this process with a hugepage pool: its templates must be rebuilt.
package memorybacking

import (
	"os"
	"strconv"
)

func Ordinary() bool { return os.Getenv("E2B_MEMORY_BACKING") == "ordinary" }

// BudgetBytes is the physical sandbox budget, excluding host/runtime headroom.
// An invalid opt-in budget is zero, so placement fails closed.
func BudgetBytes() uint64 {
	n, err := strconv.ParseUint(os.Getenv("E2B_MEMORY_BUDGET_MIB"), 10, 40)
	if err != nil {
		return 0
	}
	return n * 1024 * 1024
}

// ReportFreePages opts the isolated pool into guest-to-host reclamation.
// It requires a freshly rebuilt template carrying the balloon device state.
func ReportFreePages() bool { return Ordinary() && os.Getenv("E2B_MEMORY_REPORT_FREE_PAGES") == "true" }

// PressurePercent bounds the dedicated pool's observed host utilization.
// Invalid overrides fail closed. The default remains 75 percent.
func PressurePercent() uint64 {
	s := os.Getenv("E2B_MEMORY_PRESSURE_PERCENT")
	if s == "" {
		return 75
	}
	n, err := strconv.ParseUint(s, 10, 8)
	if err != nil || n < 50 || n > 90 {
		return 0
	}
	return n
}

// TrimGuestCache opts the isolated pool into the existing pre-pause guest
// sync/drop-caches chain, including snapshots used to build fresh templates.
func TrimGuestCache() bool { return Ordinary() && os.Getenv("E2B_MEMORY_TRIM_GUEST_CACHE") == "true" }

// DemandOnly trades resume prefetch and its access trace for density in the
// isolated pool. All guest data still faults through the normal backing path.
func DemandOnly() bool { return Ordinary() && os.Getenv("E2B_MEMORY_DEMAND_ONLY") == "true" }
