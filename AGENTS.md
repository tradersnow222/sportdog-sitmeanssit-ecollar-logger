# Agent notes

This repo follows `.cursor/rules/git-workflow.mdc`.

- Do all work on a branch and open a pull request. Never commit or push to `main`.
- Never merge your own pull request. Never force-push; add new commits instead.
- A merge needs a PASS from a reviewer who did not write the PR, Matt's OK for that exact PR, and a squash merge.
- Keep commits focused and say why in the message.
- No secrets or private details in the repo (Wi-Fi names, tokens, rclone config, Drive IDs, keys, emails, IPs, real hostnames). Use placeholders like `ecollar-pi.local`.
- Every README claim links to a test or a log line. Label anything unproven as unverified until calibration on the real remote passes.
- Synthetic data must be labeled synthetic. Never present it as a real capture.
- Run the tests in `docs/VERIFY.md` before asking for review and put the results in the PR body.
