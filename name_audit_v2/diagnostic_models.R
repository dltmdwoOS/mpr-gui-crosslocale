# Refit on paired original-grid responses, preserving the old sum coding and Laplace
# target. Do not mutate the original 36-cell validation or use the method's predictions.
suppressPackageStartupMessages(source("01_code/analysis/glmm_utils.R"))
options(readr.num_threads=1)
a <- commandArgs(TRUE)
stopifnot(length(a)==4)
root <- a[1]
model <- a[2]
sample <- a[3]
job <- a[4]
out <- file.path(root,'tables',paste(model,sample,job,'csv',sep='.'))
stopifnot(!file.exists(out))
raw <- read.csv(gzfile(file.path(root,paste0(model,'.csv.gz'))),check.names=FALSE, stringsAsFactors=FALSE)
stopifnot(nrow(raw)==79020, all(table(raw$parallel_id)==36), !anyDuplicated(raw[1:3]),
          all((raw$question_language==raw$gui_language)==raw$matched),
          !anyNA(raw), all(raw$y %in% 0:1),all(raw$v2 %in% 0:1))
if (sample=='v1') {
  d <- raw
} else {
  d <- raw[raw$keep==1,]
  if (sample=='no_pending') d <- d[d$pending==0,]
  if (sample=='complete_grid') d <- d[d$parallel_id %in% names(which(table(d$parallel_id)==36)),]
  if (sample!='common_v1') d$y <- d$v2
}
if (job %in% c('REL','GEE')) d <- d[d$dimension=='rel',]
d <- d %>% mutate(parallel_id=factor(parallel_id),
    question_language=factor(question_language,levels=LANGUAGES),
    gui_language=factor(gui_language,levels=LANGUAGES),
    dimension=factor(dimension,levels=DIMENSIONS), matched_num=as.integer(matched))
stopifnot(!anyNA(d))
if (job %in% c('REL','GEE')) {
  d$text_dependency <- factor(d$text_dependency,levels=c('independent','dependent'))
  stopifnot(!anyNA(d$text_dependency))
}
diagnostics <- NULL
mtest <- NA_real_
fit <- function(eq,fast=FALSE) {
  glmer(eq,data=d,family=binomial("logit"),nAGQ=1,
        control=glmm_control(fast=fast,optimizer_print_every=0L),verbose=0L)
}
diagml <- function(z) {
  g <- model_diagnostics(z,"glmer")
  diagnostics <<- list(sd=as.numeric(g$random_effect_sd),gradient=g$max_absolute_gradient,
                       hessian=g$hessian_min_eigenvalue,singular=g$singular,
                       logLik=g$log_likelihood,messages=g$convergence_messages)
  stopifnot(z@optinfo$conv$opt==0L)
}
tablecell <- function(kind, contrast, pp, lo, hi, ci='MVN_2000_SD_plugin') {
  x <- c(list(model=model,sample=sample,analysis=kind,n=nrow(d),items=nlevels(d$parallel_id),
       contrast=contrast,estimate=100*pp,lo=100*lo,hi=100*hi,interval=ci,
       LRT_matched_by_dependency=mtest), diagnostics)
  as.data.frame(x,stringsAsFactors=FALSE)
}
if (job=='REL' || job=='GEE') {
  fe <- y ~ question_language * text_dependency + gui_language * text_dependency + matched_num * text_dependency
  grid <- function(label,v) data.frame(question_language=factor(LANGUAGES,levels=LANGUAGES),
    gui_language=factor(LANGUAGES,levels=LANGUAGES),text_dependency=factor(label,levels=levels(d$text_dependency)),
    matched_num=v)
  if (job=='REL') {
    primary <- fit(update(fe,. ~ . + (1|parallel_id)))
    nested <- fit(y ~ question_language * text_dependency + gui_language * text_dependency + matched_num + (1|parallel_id))
    mtest <- pchisq(2*as.numeric(logLik(primary)-logLik(nested)),1,lower.tail=FALSE)
    diagml(primary)
    if (length(nested@optinfo$conv$lme4$messages)>0) diagnostics$messages <- paste(diagnostics$messages, paste(nested@optinfo$conv$lme4$messages, collapse=','))
    set.seed(42L)
    beta <- fixef(primary)
    draws <- MASS::mvrnorm(n=2000L,mu=beta,Sigma=as.matrix(vcov(primary)))
    sd <- item_intercept_sd(primary)
    prob <- function(lab,v) {
      x <- fixed_model_matrix(primary,grid(lab,v))
      eta <- x%*%t(rbind(beta,draws))
      colMeans(marginal_probability_from_eta(eta,sd))
    }
    cell <- function(label,z) tablecell('REL_GLMM',label,z[1],quantile(z[-1],.025),quantile(z[-1],.975))
  } else {
    # Newly specified, model-adjusted GEE cross-check. Not an archived fit.
    d <- d[order(d$parallel_id,d$question_language,d$gui_language),]
    d$cluster <- as.integer(d$parallel_id)
    z <- geepack::geeglm(fe,id=cluster,data=d,family=binomial(),corstr='exchangeable',std.err='san.se')
    stopifnot(z$geese$error==0)
    diagnostics <- list(sd=NA_real_,gradient=NA_real_,hessian=NA_real_,singular=NA,
                        logLik=NA_real_,messages='')
    prob <- function(lab,v) {
      x <- model.matrix(delete.response(terms(fe)),grid(lab,v))
      stopifnot(identical(colnames(x),names(coef(z))))
      p <- plogis(as.numeric(x%*%coef(z)))
      c(mean(p),colMeans(p*(1-p)*x))
    }
    cell <- function(label,t) {
      se <- sqrt(as.numeric(t[-1]%*%vcov(z)%*%t[-1]))
      tablecell('new_GEE',label,t[1],t[1]-qnorm(.975)*se,t[1]+qnorm(.975)*se,'robust_delta')
    }
  }
  ind <- prob("independent",1L)-prob("independent",0L)
  dep <- prob("dependent",1L)-prob("dependent",0L)
  res <- bind_rows(cell('independent',ind),cell('dependent',dep),cell('DID',dep-ind))
} else {
  if(job=='RQ1') {
    m <- fit(y~question_language + gui_language + dimension + matched_num + (1|parallel_id))
    diagml(m)
    diag_grid <- tidyr::expand_grid(question_language=LANGUAGES,dimension=DIMENSIONS) %>%
      mutate(gui_language=question_language,matched_num=1L) %>% coerce_prediction_grid(d) %>%
      left_join(dimension_weights(d),by='dimension')
    stat <- simulate_marginal_probability_contrast(m,diag_grid,mutate(diag_grid,matched_num=0L),diag_grid$dimension_weight)
    res <- tablecell('RQ1','overall',stat$estimate,stat$conf.low,stat$conf.high)
  } else {
    stopifnot(job=='RQ2')
    m <- fit(y~question_language*dimension + gui_language*dimension + matched_num*dimension +
                (1|parallel_id),fast=TRUE)
    diagml(m)
    res <- lapply(DIMENSIONS,function(v) {
      grid <- tibble(question_language=LANGUAGES, gui_language=LANGUAGES,dimension=v,matched_num=1L) %>%
        coerce_prediction_grid(d)
      stat <- simulate_marginal_probability_contrast(m,grid,mutate(grid,matched_num=0L),rep(1,6))
      tablecell('RQ2',toupper(v),stat$estimate,stat$conf.low,stat$conf.high)
    }) %>% bind_rows()
  }
}
stopifnot(all(is.finite(res$estimate)),all(is.finite(res$lo)),all(is.finite(res$hi)))
tmp <- paste0(out,'.tmp')
write.csv(res,tmp,row.names=FALSE,na='')
stopifnot(file.rename(tmp,out))
