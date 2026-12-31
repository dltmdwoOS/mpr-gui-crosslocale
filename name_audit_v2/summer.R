# Reproduce the early RQ4 matched endpoint, including original RNG order.
# Equal remaining GUI target weights within each item for incomplete grids.
arg <- commandArgs(trailingOnly=TRUE)
base <- arg[[1]]
tab <- read.csv(file.path(base,"rq4.csv"))
invisible(Sys.setlocale("LC_COLLATE","C"))
out <- list()
for (m in c("qwen","internvl")){
 old <- read.csv(file.path(base,paste0("rq4_",m,".csv")))
 for (v in c("v1","common_v1","common_v2","no_pending","change")){
  u <- tab[tab$model==m & tab$sample==ifelse(v=="change","common_v2",v),]
  if (v=="change"){
    z <- tab[tab$model==m & tab$sample=="common_v1",]
    stopifnot(identical(u[1:6]$parallel_id,z[1:6]$parallel_id),identical(u$gui,z$gui))
    u$target <- u$target-z$target
    u$o <- u$o-z$o
  }
  set.seed(42)
  diffs <- list()
  for (d in c("independent","dependent")){
    a <- u[u$dep==d,]
    f <- aggregate(a[c("o","target")],list(id=a$parallel_id),mean)
    f <- f[order(f$id),]
    val <- f$target-f$o
    boot <- replicate(2000,mean(sample(val,length(val),replace=TRUE)))
    diff <- mean(val)
    b <- quantile(boot,c(.025,.975))
    diffs[[d]] <- c(diff,boot)
    if (v=="v1"){
      ref <- old[old$text_dependency==d,]
      stopifnot(abs(diff-ref$oracle_recoverable_gap)<1e-10)
      stopifnot(max(abs(b-c(ref$gap_conf_low,ref$gap_conf_high)))<1e-10)
    }
    out[[length(out)+1]] <- data.frame(model=m,sample=v,group=d,items=nrow(f),target_units=nrow(a),
        directed=sum(a$mismatch_n),O=100*mean(f$o),endpoint=100*mean(f$target),estimate=100*diff,
        lo=100*b[1],hi=100*b[2],reps=2000,seed=42,row.names=NULL)
  }
  x <- diffs[["dependent"]]-diffs[["independent"]]
  b <- quantile(x[-1],c(.025,.975))
  out[[length(out)+1]] <- data.frame(model=m,sample=v,group="interaction",items=length(unique(u$parallel_id)),
      target_units=nrow(u),directed=sum(u$mismatch_n),O=NA,endpoint=NA,estimate=100*x[1],
      lo=100*b[1],hi=100*b[2],reps=2000,seed=42,row.names=NULL)
 }
}
write.csv(do.call(rbind,out),file.path(arg[[2]],'summer_endpoint.csv'),row.names=FALSE,na="")
