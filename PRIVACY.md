# Privacy Policy — Book Publishing Agent (PublisheR AI)

**Effective Date:** 2026-12-11  
**Maintainer:** Alpesh Thakor (thakoralpesh3)

## 1. Scope
This Privacy Policy applies to **Book Publishing Agent (PublisheR AI)** (book authoring, cover validation, and KDP/Flipkart catalog preparation agent).

## 2. Data Collection & Storage
- **No Unsolicited Telemetry:** This repository does not sell or share personal data with third-party data brokers.
- **Project-Specific Data Handling:** Stores manuscripts, covers, and sales CSVs locally; AI generation uses user-configured Gemini API keys.

## 3. Credentials & Secrets
- API keys, OAuth tokens, keystores, and `.env` files are excluded via `.gitignore` and must never be committed to version control.
- When optional external APIs (such as Google Gemini, YouTube Data API, GitHub Actions, Telegram, or ntfy) are enabled by the user, requests are governed by those providers' respective privacy policies.

## 4. Security & Retention
Data, logs, and artifacts stored locally or in private repositories remain under the owner's control and can be deleted at any time by removing the local data directory or repository artifacts.

## 5. Contact
For privacy or access questions, contact the repository owner (`thakoralpesh3` on GitHub).
