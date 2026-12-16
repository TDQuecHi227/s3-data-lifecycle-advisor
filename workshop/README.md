# FCAJ workshop site

Hugo site (theme `hugo-theme-learn`, English + Vietnamese) for the S3 Data Lifecycle Advisor workshop.

- Content: `content/` (`2-Proposal`, `5-Workshop`), images: `static/images/`.
- **Build with Hugo extended 0.124.1.** Newer Hugo removed `getJSON`; older Hugo lacks `hugo.IsMultilingual`.

```powershell
cd workshop
hugo server        # http://localhost:1313/s3-data-lifecycle-advisor/
hugo --minify      # output in workshop/public (git-ignored)
```

Published by `.github/workflows/pages.yml` on every push to `main` that touches `workshop/`.
