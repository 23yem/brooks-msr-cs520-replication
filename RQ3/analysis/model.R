# S7b: models for H1/H2 and the robustness suite R1-R10, on data/frame.csv (`make frame`).
# Frozen specification: docs/05-analysis-plan.md. Do not change terms here without
# updating that file and logging the change in docs/decisions.md.
#
# Usage: Rscript analysis/model.R [frame.csv] [out_dir]     (defaults: data/frame.csv, reports)
# Needs: glmmTMB emmeans DHARMa dplyr. Base R reads the CSV (arrow does not install here).
# Writes: <out_dir>/robustness.csv and <out_dir>/model_results.md.
#
# R11 (add living-only PRs, D10) is not run: those PRs are not in the frame, because S2
# drops PRs with no guidance spec, and scoring them needs a separate S5 run on the base-commit
# living spec. It would be a new pipeline branch, not a model variation.

suppressPackageStartupMessages({
  library(dplyr); library(glmmTMB); library(emmeans); library(DHARMa)
})

args <- commandArgs(trailingOnly = TRUE)
frame_csv <- if (length(args) >= 1) args[1] else "data/frame.csv"
out_dir   <- if (length(args) >= 2) args[2] else "reports"
dir.create(out_dir, showWarnings = FALSE, recursive = TRUE)

raw <- read.csv(frame_csv, stringsAsFactors = FALSE)
# Reference agent = the largest named agent. "other" pools small agents (agent.min_prs_per_agent)
# and is not a meaningful reference, so it is skipped.
agent_n <- sort(table(raw$agent), decreasing = TRUE)
ref_agent <- names(agent_n)[names(agent_n) != "other"][1]

d <- raw |>
  mutate(agent = relevel(factor(agent), ref = ref_agent),
         how_detail = as.numeric(how_detail),
         log_spec_words = log1p(spec_words),
         log_pr_churn = log1p(pr_churn),
         task_type = relevel(factor(task_type), ref = "feature"),
         merge_month = factor(merge_month),
         spec_truncated = as.logical(spec_truncated),
         any_revert_30d = as.integer(reverts_30d > 0))

controls <- c("what_detail", "log_spec_words", "log_pr_churn", "n_code_files", "n_reviews",
              "task_type", "complexity", "baseline_churn", "merge_month")
need <- c("fixes_30d", "how_detail", "how_detail_mean", "agent", "repo_name", controls)
n_in <- nrow(d)
d <- d[complete.cases(d[, need]), ]   # baseline_churn is NULL when a repo log failed (D13)
n_dropped_na <- n_in - nrow(d)

ctl <- paste(controls, collapse = " + ")
full_rhs <- paste("how_detail * agent +", ctl, "+ (1 | repo_name)")
# Main-effects model = the interaction model minus how_detail:agent (agent main effect stays).
main_rhs <- paste("how_detail + agent +", ctl, "+ (1 | repo_name)")

# Fit a glmmTMB model; keep every warning (nothing is silenced), return NULL on error.
fit <- function(formula, data, family = nbinom2, ...) {
  warns <- character(0)
  m <- tryCatch(
    withCallingHandlers(
      glmmTMB(formula, family = family, data = data, ...),
      warning = function(w) { warns <<- c(warns, conditionMessage(w)); invokeRestart("muffleWarning") }),
    error = function(e) { warns <<- c(warns, paste("ERROR:", conditionMessage(e))); NULL })
  # Converged = optimizer code 0, positive-definite Hessian and finite standard errors.
  ok <- function(m) !is.null(m) && isTRUE(m$sdr$pdHess) && m$fit$convergence == 0 &&
    all(is.finite(sqrt(diag(vcov(m)$cond))))
  if (!ok(m) && !is.null(m)) {
    # One retry with a different optimizer. Same model, same terms; both outcomes are reported.
    m2 <- tryCatch(suppressWarnings(update(m, control = glmmTMBControl(
      optimizer = optim, optArgs = list(method = "BFGS")))), error = function(e) NULL)
    if (ok(m2)) {
      warns <- c(warns, "first fit did not converge; refit with optim/BFGS converged")
      m <- m2
    } else warns <- c(warns, "refit with optim/BFGS did not converge either")
  }
  list(m = m, warns = unique(warns), ok = ok(m))
}

# One IRR + Wald 95% CI row per coefficient whose name starts with `term`.
irr_rows <- function(id, label, f, term, data) {
  empty <- data.frame(id = id, variation = label, term = term, n = nrow(data),
                      n_repos = length(unique(data$repo_name)), irr = NA_real_, ci_low = NA_real_,
                      ci_high = NA_real_, p = NA_real_, converged = FALSE,
                      warnings = paste(f$warns, collapse = " | "))
  if (is.null(f$m)) return(empty)
  cf <- summary(f$m)$coefficients$cond
  rows <- cf[startsWith(rownames(cf), term) & !grepl(":", rownames(cf)), , drop = FALSE]
  if (nrow(rows) == 0) return(empty)
  data.frame(id = id, variation = label, term = rownames(rows), n = nrow(data),
             n_repos = length(unique(data$repo_name)),
             irr = exp(rows[, "Estimate"]),
             ci_low = exp(rows[, "Estimate"] - qnorm(.975) * rows[, "Std. Error"]),
             ci_high = exp(rows[, "Estimate"] + qnorm(.975) * rows[, "Std. Error"]),
             p = rows[, ncol(rows)], converged = f$ok,
             warnings = paste(f$warns, collapse = " | "), row.names = NULL)
}

fmt_row <- function(r) sprintf("%-4s %-46s %-18s n=%-5d IRR %.3f [%.3f, %.3f]%s",
  r$id, r$variation, r$term, r$n, r$irr, r$ci_low, r$ci_high,
  ifelse(r$converged, "", "  (NOT CONVERGED / non-PD Hessian)"))

# ---- H1 + H2 ----
f_main <- fit(as.formula(paste("fixes_30d ~", main_rhs)), d)
f_full <- fit(as.formula(paste("fixes_30d ~", full_rhs)), d)
stopifnot(!is.null(f_main$m), !is.null(f_full$m))
m_main <- f_main$m; m_full <- f_full$m

h1 <- irr_rows("H1", "main-effects model, fixes_30d", f_main, "how_detail", d)
cat("\n== H1: IRR for one level more how-detail (main-effects model) ==\n")
cat(fmt_row(h1), "\n")

lrt <- anova(m_main, m_full)
cat("\n== H2: likelihood-ratio test for how_detail x agent ==\n"); print(lrt)
slopes <- as.data.frame(summary(emtrends(m_full, ~ agent, var = "how_detail"), infer = TRUE))
slopes <- data.frame(agent = slopes$agent, irr = exp(slopes$how_detail.trend),
                     ci_low = exp(slopes$asymp.LCL), ci_high = exp(slopes$asymp.UCL),
                     p = slopes$p.value)
cat("\n== H2: per-agent how_detail IRR (interaction model) ==\n"); print(slopes, digits = 3)

cat("\n== Diagnostics (interaction model) ==\n")
res <- simulateResiduals(m_full)
t_disp <- testDispersion(res, plot = FALSE)
t_zi   <- testZeroInflation(res, plot = FALSE)
t_unif <- testUniformity(res, plot = FALSE)
print(t_disp); print(t_zi); print(t_unif)
zi_flag <- t_zi$p.value < 0.05 && unname(t_zi$statistic) > 1   # more zeros than simulated

# ---- Robustness suite ----
nb <- function(outcome, rhs = main_rhs) as.formula(paste(outcome, "~", rhs))
out <- list(h1)
add <- function(id, label, f, term, data) {
  r <- irr_rows(id, label, f, term, data); out[[length(out) + 1]] <<- r
  for (i in seq_len(nrow(r))) cat(fmt_row(r[i, ]), "\n")
  if (nzchar(r$warnings[1])) cat("     warnings:", r$warnings[1], "\n")
}
cat("\n== Robustness: how_detail IRR per variation ==\n")

add("R1a", "14-day window (fixes_14d)", fit(nb("fixes_14d"), d), "how_detail", d)
add("R1b", "90-day window (fixes_90d)", fit(nb("fixes_90d"), d), "how_detail", d)
add("R2", "same-file fixes (samefile_fixes_30d)", fit(nb("samefile_fixes_30d"), d),
    "how_detail", d)
d3 <- droplevels(subset(d, link_tier == "A"))
add("R3", "Tier A links only", fit(nb("fixes_30d"), d3), "how_detail", d3)
add("R4", "how_detail_mean (mean of the LLM scores)",
    fit(nb("fixes_30d", sub("how_detail", "how_detail_mean", main_rhs, fixed = TRUE)), d),
    "how_detail_mean", d)
d5 <- droplevels(subset(d, spec_mode == "proposal"))
add("R5", "spec_mode = proposal only", fit(nb("fixes_30d"), d5), "how_detail", d5)
agents_per_repo <- tapply(as.character(d$agent), d$repo_name, function(x) length(unique(x)))
d6 <- droplevels(d[d$repo_name %in% names(agents_per_repo)[agents_per_repo >= 2], ])
# Repo as a FIXED effect (no random intercept): only within-repo agent/how-detail contrasts.
rhs6 <- paste("how_detail + agent +", ctl, "+ repo_name")
add("R6", "repos with >=2 agents, repo fixed effects", fit(nb("fixes_30d", rhs6), d6),
    "how_detail", d6)
d$how_f <- factor(d$how_detail)
rhs7 <- sub("how_detail", "how_f", main_rhs, fixed = TRUE)
f7 <- fit(nb("fixes_30d", rhs7), d)
add("R7", "how_detail as a factor (vs lowest level)", f7, "how_f", d)
if (!is.null(f7$m)) {
  lrt7 <- anova(m_main, f7$m)   # linear vs factor coding
  cat("     R7 linearity LRT (linear vs factor): p =", signif(lrt7$`Pr(>Chisq)`[2], 3), "\n")
}
if (zi_flag) {
  add("R8", "zero-inflated NB (ziformula = ~1)", fit(nb("fixes_30d"), d, ziformula = ~ 1),
      "how_detail", d)
} else {
  cat("R8   skipped: DHARMa did not flag excess zeros\n")
  out[[length(out) + 1]] <- data.frame(id = "R8", variation = "zero-inflated NB (skipped: no excess zeros flagged)",
    term = "how_detail", n = nrow(d), n_repos = length(unique(d$repo_name)), irr = NA_real_,
    ci_low = NA_real_, ci_high = NA_real_, p = NA_real_, converged = NA, warnings = "")
}
d9 <- droplevels(subset(d, !spec_truncated))
add("R9", "drop specs truncated at scoring.max_spec_chars", fit(nb("fixes_30d"), d9),
    "how_detail", d9)
add("R10", "any revert in 30d (logistic; odds ratio, not IRR)", fit(nb("any_revert_30d"), d, family = binomial),
    "how_detail", d)

rob <- do.call(rbind, out)
write.csv(rob, file.path(out_dir, "robustness.csv"), row.names = FALSE)

# ---- model_results.md ----
f3 <- function(x) formatC(x, format = "f", digits = 3)
ci <- function(r) sprintf("%s [%s, %s]", f3(r$irr), f3(r$ci_low), f3(r$ci_high))
md <- c(
  "# Model results (S7b)", "",
  sprintf("Generated by `analysis/model.R` from `%s`. Specification: `docs/05-analysis-plan.md`.", frame_csv), "",
  sprintf("- PRs in model: %d in %d repos (%d dropped for missing covariates, mostly `baseline_churn`).",
          nrow(d), length(unique(d$repo_name)), n_dropped_na),
  sprintf("- Reference agent: `%s`. NB2 GLMM (glmmTMB), repo random intercept.", ref_agent),
  sprintf("- Convergence: main %s, interaction %s.", ifelse(f_main$ok, "ok", "NOT OK (non-PD Hessian or optimizer code)"),
          ifelse(f_full$ok, "ok", "NOT OK")),
  if (length(f_main$warns) + length(f_full$warns) > 0)
    paste("- Fit warnings:", paste(unique(c(f_main$warns, f_full$warns)), collapse = " | ")),
  "", "## H1: one more how-detail level (main-effects model)", "",
  sprintf("IRR = %s (Wald 95%% CI), p = %s.", ci(h1), signif(h1$p, 3)), "",
  "## H2: how_detail x agent", "",
  sprintf("Likelihood-ratio test, interaction vs main effects: chi2(%d) = %.2f, p = %s.",
          as.integer(lrt$`Chi Df`[2]), lrt$Chisq[2], signif(lrt$`Pr(>Chisq)`[2], 3)), "",
  "Per-agent how_detail IRR (interaction model, `emtrends`):", "",
  "| agent | IRR | 95% CI | p |", "|---|---|---|---|",
  sprintf("| %s | %s | [%s, %s] | %s |", slopes$agent, f3(slopes$irr), f3(slopes$ci_low),
          f3(slopes$ci_high), signif(slopes$p, 3)),
  if (any(!is.finite(slopes$ci_low) | !is.finite(slopes$ci_high)))
    "\nA slope with a non-finite CI is not identified (too few PRs or too little how_detail variation for that agent); read it as missing.",
  "", "## DHARMa diagnostics (interaction model)", "",
  sprintf("- Dispersion: statistic %.3f, p = %s.", unname(t_disp$statistic), signif(t_disp$p.value, 3)),
  sprintf("- Zero-inflation: observed/expected zeros %.3f, p = %s. %s", unname(t_zi$statistic),
          signif(t_zi$p.value, 3), ifelse(zi_flag, "Flagged, so R8 ran.", "Not flagged, so R8 was skipped.")),
  sprintf("- Uniformity (KS): p = %s.", signif(t_unif$p.value, 3)),
  "", "## Robustness (how_detail IRR; `reports/robustness.csv` has the full table)", "",
  "| id | variation | term | n | IRR | 95% CI | converged |", "|---|---|---|---|---|---|---|",
  sprintf("| %s | %s | %s | %d | %s | [%s, %s] | %s |", rob$id, rob$variation, rob$term, rob$n,
          f3(rob$irr), f3(rob$ci_low), f3(rob$ci_high), rob$converged),
  "", "R11 (living-only PRs, D10) is not run: those PRs are not in the frame. "
)
writeLines(md[!vapply(md, is.null, logical(1))], file.path(out_dir, "model_results.md"))
cat("\nWrote", file.path(out_dir, "robustness.csv"), "and", file.path(out_dir, "model_results.md"), "\n")
