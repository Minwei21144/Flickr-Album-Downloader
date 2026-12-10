# Download website

GitHub Pages serves the [English download page](https://minwei21144.github.io/Flickr-Album-Downloader/) and its [Traditional Chinese version](https://minwei21144.github.io/Flickr-Album-Downloader/zh-tw/). Edit the templates, translations and CSS in this directory. The screenshot comes from `docs/images/app-screenshot.png`.

The [Pages workflow](../.github/workflows/pages.yml) uses the latest published stable GitHub Release, not the version on the development branch. It publishes only if all seven platform assets are present. Updates to the site and successful tagged desktop builds trigger a deployment; maintainers can also run **Deploy download page** manually on `main`.

## Google Search Console

1. Add the URL-prefix property `https://minwei21144.github.io/Flickr-Album-Downloader/` and choose **HTML tag** verification.
2. In the repository's **Settings > Secrets and variables > Actions > Variables**, set `GOOGLE_SITE_VERIFICATION` to the tag's **content value only**. This is a public verification marker, not an account password or API token.
3. Run **Deploy download page** on `main`, wait for the deployment to succeed, and return to Search Console to verify. Keep the variable in place to retain verification.
4. Submit `sitemap.xml` in **Sitemaps**. Use **URL Inspection** on both language URLs to request indexing. Google decides whether and when to index each URL.
