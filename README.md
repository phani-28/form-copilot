@'
# Form Copilot

Local-assisted autofill CLI for standard HTML/portal forms using Playwright over Chrome DevTools Protocol (CDP) and an encrypted profile vault (`cryptography.fernet` + `keyring`).

## Safety & Scope
- **Fail-closed:** Skips `password`/action inputs, ambiguous dropdowns, and unmapped sections; never auto-submits.
- **Human-in-the-loop:** Review every field, solve CAPTCHAs/OTPs manually, and respect each portal's Terms of Service.
- **Not affiliated** with any exam board, government agency, or educational institution.

## Quick Start
1. Launch Chrome with remote debugging:
   `chrome.exe --remote-debugging-port=9222 --user-data-dir=C:\form-copilot-chrome`
2. Create and seal your vault from `config/profile.example.json` (keep `profiles/` gitignored).
3. Run tests: `pytest -v`
4. Run filler: `python src/form_copilot/filler.py`
'@ | Set-Content -Encoding UTF8 README.md