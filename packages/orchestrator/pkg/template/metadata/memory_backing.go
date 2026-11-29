package metadata

import "fmt"

// WithMemoryBacking records the VM's actual backing when a snapshot is made.
func (t Template) WithMemoryBacking(hugePages bool) Template {
	t.MemoryBacking = "ordinary"
	if !hugePages && t.Version <= DeprecatedVersion {
		t.Version = DeprecatedVersion + 1
	}
	if hugePages {
		t.MemoryBacking = "hugepages"
	}
	return t
}

// ValidateMemoryBacking refuses an incompatible snapshot before memory is mapped.
// Older snapshots predate ordinary pools and therefore default to hugepages.
func (t Template) ValidateMemoryBacking(ordinary bool) error {
	actual := t.MemoryBacking
	if actual == "" {
		actual = "hugepages"
	}
	wanted := "hugepages"
	if ordinary {
		wanted = "ordinary"
	}
	if actual != wanted {
		return fmt.Errorf("snapshot memory backing %q is incompatible with %q pool; rebuild the template", actual, wanted)
	}
	return nil
}
