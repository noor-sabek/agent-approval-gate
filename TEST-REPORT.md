# Test Report — Agent Approval Gate

Date: 2027-01-01 · Runner: pytest · Result: **26 passed, 0 failed · Success rate: 100%** (14 functional tests + 12 break attempts in `tests/test_break_attempts.py`; visual version: `test-dashboard.html`)

| ID | Area | Test case | Expected result | Status |
|----|------|-----------|-----------------|--------|
| TC-01 | Core gate | Reads are free | Read actions execute immediately and are only logged | Pass |
| TC-02 | Core gate | Effort estimation table | Estimates match the configured table per request type and team size | Pass |
| TC-03 | Core gate | Write blocked until approved | Executing a pending proposal raises PermissionError; after approval it executes | Pass |
| TC-04 | Core gate | Rejected proposal never executes | A rejected proposal raises PermissionError on every execution attempt | Pass |
| TC-05 | Audit | Audit log records events | Reads, proposals, decisions and executions all appear in the audit log | Pass |
| TC-06 | Security | Audit chain verifies and detects tampering | An untouched log verifies OK; editing one recorded line breaks verification at that line | Pass |
| TC-07 | Security | Token required and single-use | Execution without a token fails, with a wrong token fails, with the issued token succeeds once, and a replay of the same token fails | Pass |
| TC-08 | Security | Expired approval cannot execute | An approval past its expiry is refused even with the correct token | Pass |
| TC-09 | Security | Critical action needs two distinct approvers | A delete stays pending after one approval and after the same approver twice; the second distinct approver completes it | Pass |
| TC-10 | Policy | Small write auto-approved and runs | grant_workspace_access for 2 users is approved by policy and executes without a human | Pass |
| TC-11 | Policy | Write over the limit waits for a human | grant_workspace_access for 14 users stays pending for a human decision | Pass |
| TC-12 | Policy | Keyword always escalates | The keyword "permanent" in the reason sends even a small write to a human | Pass |
| TC-13 | Policy | Denied action refused outright | drop_database is rejected by policy at proposal time | Pass |
| TC-14 | Advisor | Brief informs but never decides | The brief reports scope and flags, and the proposal stays pending after it is built | Pass |

## Coverage by area

| Area | Tests | Passed | Success rate |
|------|-------|--------|--------------|
| Core gate | 4 | 4 | 100% |
| Audit | 1 | 1 | 100% |
| Security layer | 4 | 4 | 100% |
| Policy engine | 4 | 4 | 100% |
| Advisor sub-agent | 1 | 1 | 100% |
| Break attempts | 12 | 12 | 100% |
| **Total** | **26** | **26** | **100%** |

## Notes

- Tests run on demo data only, in temporary directories; no real system is touched.
- The end-to-end demo (`demo.py`) was also run in full on 2027-01-01 and completed all six acts, including the policy auto-approval, the advisor brief, the two-approver critical flow and the audit chain verification.
