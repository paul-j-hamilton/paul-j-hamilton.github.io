# Export each Shiny app in demos/_source/<name> to a static Shinylive site in demos/apps/<name>.
# The apps then run entirely in the visitor's browser (R compiled to WebAssembly), with no server.
# Run from the repository root:  Rscript scripts/export_demos.R   (or: make demos)
# Needs the shinylive package and the packages the apps load (listed in .github/workflows/publish.yml).
# The sources sit in a folder starting with "_" so that Quarto does not render their .Rmd text as pages.

src <- file.path("demos", "_source")
dest <- file.path("demos", "apps")
unlink(dest, recursive = TRUE)

apps <- list.dirs(src, recursive = FALSE, full.names = FALSE)
apps <- apps[file.exists(file.path(src, apps, "app.R"))]

titles <- c(
  overfitting = "Overfitting",
  guinness    = "Statistics at Guinness: Gosset's dilemma",
  "spam-roc"  = "Spam detection: the ROC curve",
  power       = "Statistical power in an A/B test",
  "wine-tasting" = "Can you taste the price? A blind wine tasting"
)
stopifnot(all(apps %in% names(titles)))

for (name in apps) {
  message("Exporting ", name)
  shinylive::export(file.path(src, name), dest, subdir = name, quiet = TRUE)

  # Shinylive titles every page "Shiny App"; use the app's own name for the browser tab.
  page <- file.path(dest, name, "index.html")
  html <- readLines(page, warn = FALSE)
  html <- sub("<title>[^<]*</title>", paste0("<title>", titles[[name]], "</title>"), html)
  writeLines(html, page)
}
message("Exported ", length(apps), " apps to ", dest)
