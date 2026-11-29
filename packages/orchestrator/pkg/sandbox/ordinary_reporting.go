//go:build linux

package sandbox

import (
	"context"
	"fmt"
	"time"
)

// Linux6.1 resets this setting when the balloon device registers. Apply it
// after envd is ready, and persist an envd pre-start hook for later cold boots.
const ordinaryReportingSetup = `set -eu
p=/sys/module/page_reporting/parameters/page_reporting_order
test -w "$p"
printf '0\n' > "$p"
test "$(cat "$p")" = 0
mkdir -p /etc/systemd/system/envd.service.d
cat > /etc/systemd/system/envd.service.d/40-ordinary-reporting.conf <<'EOF'
[Service]
ExecStartPre=+/bin/sh -ec 'echo 0 > /sys/module/page_reporting/parameters/page_reporting_order'
EOF
`

// ConfigureOrdinaryPageReporting fails the build if the requested reporting
// policy cannot be applied. Hugepage and non-reporting builds do no guest work.
func (s *Sandbox) ConfigureOrdinaryPageReporting(ctx context.Context) error {
	if s.Config.HugePages || !s.Config.FreePageReporting {
		return nil
	}
	if s.Config.GuestProfile().Capabilities().NoReclaim {
		return fmt.Errorf("ordinary page reporting requires a Linux guest with writable sysfs")
	}
	const deadline = 5 * time.Second
	ctx, cancel := context.WithTimeout(ctx, deadline+reclaimOuterSlack)
	defer cancel()
	stream, err := s.StartEnvdSystemShell(ctx, "/bin/sh", []string{"-ec", ordinaryReportingSetup}, "root", deadline)
	if err != nil {
		return fmt.Errorf("configure ordinary page reporting: %w", err)
	}
	defer stream.Close()
	ended := false
	var exitCode int32
	for stream.Receive() {
		if end := stream.Msg().GetEvent().GetEnd(); end != nil {
			ended = true
			exitCode = end.GetExitCode()
		}
	}
	if err := stream.Err(); err != nil {
		return fmt.Errorf("configure ordinary page reporting stream: %w", err)
	}
	if !ended || exitCode != 0 {
		return fmt.Errorf("ordinary page reporting configuration did not succeed: ended=%t exit=%d", ended, exitCode)
	}
	return nil
}
