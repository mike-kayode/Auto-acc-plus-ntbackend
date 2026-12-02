# One-Account Creation Design

## Scope

Process one demo MT5 Pro account through the visible Exness UI after the operator has manually authenticated. The worker must stop for manual review when the UI, session, or result is uncertain.

## Requested account configuration

The default configuration for this workflow is:

| Field | Value |
|---|---|
| Account type | Pro |
| Account mode | Demo |
| Platform | MT5 |
| Nickname | `NairaTrader 500K` |
| Currency | NGN |
| Starting balance | 500,000 |
| Leverage | 1:50 |

These are demo-account settings; they do not authorize a live account or a real-money deposit. The default `TEST_MODE=true` still prevents the final create action in the worker.

## Interface recognition

The worker expects the manually authenticated Exness trading-accounts page, then follows this sequence:

1. Detect the accounts list and explicitly select Demo; the current page can default to Real.
2. Record the current demo-account identifiers.
3. Open the account-type picker and choose Pro.
4. Verify the selected account type before continuing.
5. On the setup form, verify Demo mode and configure NGN, 500,000, MT5, 1:50, and the nickname.
6. Validate all form values before the guarded final submission.

The account-type picker has appeared in two markup revisions. The current React-Native-Web picker uses `data-testid` hooks and an inner `account-row-radio-mark` to indicate selection; the legacy picker uses `data-test` and may expose a `Mui-checked` class or native radio. The page adapter accepts both attribute spellings and verifies the selected row rather than relying on a screenshot or generated CSS class. The current Personal Area labels the account list “My accounts,” defaults to the Real tab, and names its action “Create account”; select Demo first or the picker opens with `server=real`. After continuing, the current form route is `/pa/new-account/platform/Pro/demo?server=demo` (the older route used `/mt5/pro/demo`). Its final action is labeled “Create Demo account.” The setup form prefers stable hooks and falls back to accessible labels. These selector variants are covered by local DOM-replica tests.

## Pseudocode

```text
START
  load and validate configuration
  initialize SQLite and event logging
  connect to the operator's visible Chrome session
  open or reuse the Exness trading accounts page
  wait until the operator session is authenticated

  create one batch with one pending job
  claim the job
  select Demo on the accounts list
  capture the current demo account-number set as BASELINE

  click Create account
  wait for account-type page
  scroll Pro option into view
  select Pro
  verify Pro is selected and every other account type is unselected
  scroll Continue into view
  click Continue once

  wait for account setup page
  verify Demo is selected; stop if Real is selected
  select NGN and verify NGN
  enter the configured DEMO_DEPOSIT (any positive amount from `.env`) and verify the numeric value
  enter the configured NICKNAME (any nickname from `.env`) and read it back
  select the configured MAX_LEVERAGE (e.g. 1:50, 1:100, 1:500 from `.env`) and verify it
  select MT5 and verify MT5
    generate "$Manager" plus exactly five random digits using `secrets`
  encrypt and persist the password before submission
  enter the password

  scroll through the form as needed
  validate all required values
  persist READY_TO_SUBMIT

  if TEST_MODE:
      persist PAUSED and do not click Create account
      STOP

  persist SUBMITTING
  click Create account exactly once
  do not retry if the result is uncertain

  capture the post-submit account set
  reconcile AFTER minus BASELINE
  if exactly one new account:
      extract MT5 number from visible account data
      append account number + the exact current-job password + leverage + nickname to reports/report.csv
      flush, reopen, and verify the exact row
      persist verified account and SUCCESS
      only then start the next job
  otherwise:
      capture screenshot
      persist MANUAL_REVIEW
END
```

## Components

- `BrowserManager`: attaches to the operator's Chrome CDP endpoint or launches a dedicated visible Chrome profile.
- `AccountsPage`: waits for account list, selects Demo, opens account creation, and captures account identifiers.
- `OpenAccountPage`: owns only form interaction. Every control is located by accessible label/role/text, scrolled into view, acted on, and verified.
- `JobProcessor`: persists state around each step, encrypts the password before submission, and permits only one final submission click.
- `Reconciler`: accepts success only when exactly one new account identifier appears.
- SQLite repositories: authoritative state, events, and encrypted job password.

## Scroll and selector policy

1. Prefer accessible role/name and labels.
2. Use visible text and stable DOM relationships next.
3. Call `scroll_into_view_if_needed()` before interacting with controls below the viewport.
4. Never use coordinates, screenshots, generated CSS classes, or `nth-child()`.
5. If a control cannot be uniquely located or verified, stop rather than guess.

## Failure policy

- CAPTCHA, MFA, identity verification, or security challenge: pause for manual action.
- Missing or changed UI element before submission: fail the job without submitting.
- Error after submission or uncertain browser state: manual review and reconciliation; never resubmit.
- Zero or multiple new accounts after submission: manual review.

## PASSWORD GENERATION MUST NOT BE FORGOTTEN

For every account, the password is `$Manager` followed by exactly five digits generated with Python `secrets`. Generate it once, store it for the current job, use it during account creation, and write that exact value to the report. Never regenerate or replace it while reporting.

## Mandatory account report gate

For every job, capture the current account-card numbers as `before_accounts` before opening the form and generate one password in the form `$Manager` plus exactly five random digits. Keep that password associated with the job and use the same value in the form and report.

After creation, return to the trading-account list and capture the account-card numbers again. The new MT5 account is the unique number in `after_accounts - before_accounts`; never select by position, expansion state, or a previously stored number. If there is no unique number, or the job password is unavailable, stop at `MANUAL_REVIEW` without writing a record.

Append the row to `reports/report.csv` with the header `MT5 Number,Password,Leverage,Account Nickname`. Flush the file, reopen it, and confirm the new MT5 number, its exact password, configured leverage, and nickname occur on the same row. Retry a failed write before manual review. Do not start another account until this verification succeeds and the job is `SUCCESS`.
