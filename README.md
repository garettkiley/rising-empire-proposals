# Rising Empire Studios proposals

Branded GitHub Pages copy of the NacelleVerse licensor pitch deck for:

`https://proposal.risingempirestudios.com/nacelleverse/`

| Path | Source published site |
| --- | --- |
| `/nacelleverse/` | https://garettkiley.github.io/nacelleverse-tcg-proposal-79a0547bdb/ |

The original GitHub Pages URL stays unchanged. This repository only copies the currently published files, then rewrites sharing and canonical URLs to the Rising Empire Studios domain.

The site root is a neutral not-found page and does not list the deck.

## Keep the copy in sync

The source deck is still edited in its original repository. This site does not change that repository or its hosting.

`.github/workflows/sync-decks.yml` refreshes the copy:

- hourly, and on manual **Run workflow**
- clones the source repo's GitHub Pages branch
- copies published site files and assets
- rewrites `garettkiley.github.io/nacelleverse-tcg-proposal-79a0547bdb` URLs to `https://proposal.risingempirestudios.com/nacelleverse/`
- preserves the email gate and encrypted Google Form visitor tracking
- commits back to `main` only when something changed

### Permissions

The workflow needs:

- **Read** access to the public source repository and its published Pages site. No extra token is required while that repo stays public.
- **`contents: write`** on `garettkiley/rising-empire-proposals` so the default `GITHUB_TOKEN` can commit synced files. In **Settings → Actions → General**, workflow permissions must allow read and write.
- If the source repository later becomes private, add a fine-grained token with **Contents: Read** on that source repo and store it as an Actions secret, then update the sync script to use it.

The workflow never pushes to the original deck repository.

Manual local refresh:

```bash
python3 scripts/sync_decks.py
```

## Tests

Automated checks start a local server, open the deck at desktop `1440x900` and mobile `390x844`, and **block every request to the visit-tracking endpoint** so tests cannot create visitor records.

```bash
pip install playwright pillow
python -m playwright install chromium
python tests/test_site.py
```

## Custom domain

This repo includes a `CNAME` file for `proposal.risingempirestudios.com`.

To publish:

1. Merge this branch to `main`.
2. In **Settings → Pages**, set the source to **Deploy from a branch**: `main` / `/ (root)`.
3. Confirm the custom domain is `proposal.risingempirestudios.com`.
4. In DNS, add a **CNAME** record: host `proposal` → `garettkiley.github.io`.
5. After DNS resolves, enable **Enforce HTTPS** in GitHub Pages.

Do not change DNS from this repository. The original `github.io` link continues to work.
