package memorybacking

import "testing"

func TestReportingIsConfinedToTheOrdinaryPool(t *testing.T) {
	t.Setenv("E2B_MEMORY_BACKING", "")
	t.Setenv("E2B_MEMORY_REPORT_FREE_PAGES", "true")
	if Ordinary() || ReportFreePages() {
		t.Fatal("production default must remain hugepage-backed")
	}
	t.Setenv("E2B_MEMORY_BACKING", "ordinary")
	if !ReportFreePages() {
		t.Fatal("explicit ordinary-pool reclaim opt-in was ignored")
	}
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "8192")
	if BudgetBytes() != 8<<30 {
		t.Fatal("physical budget units")
	}
	t.Setenv("E2B_MEMORY_BUDGET_MIB", "-1")
	if BudgetBytes() != 0 {
		t.Fatal("invalid physical budget must fail closed")
	}
}
