/* Multi-process + crash-recovery check for LMDB on QNX. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <signal.h>
#include <sys/wait.h>
#include "lmdb.h"
#define E(x) do{int rc_=(x); if(rc_){fprintf(stderr,"%s:%d %s: %s\n",__FILE__,__LINE__,#x,mdb_strerror(rc_)); exit(1);}}while(0)
static MDB_env *open_env(void){ MDB_env*e; E(mdb_env_create(&e)); E(mdb_env_set_mapsize(e,64<<20)); E(mdb_env_set_maxreaders(e,16)); E(mdb_env_open(e,"./sdb",0,0664)); return e;}
static void writer(int id,int n){ MDB_env*e=open_env(); MDB_dbi d; MDB_txn*t; char k[32],v[64];
  for(int i=0;i<n;i++){ E(mdb_txn_begin(e,NULL,0,&t)); E(mdb_dbi_open(t,NULL,0,&d));
    snprintf(k,sizeof k,"w%d-%06d",id,i); snprintf(v,sizeof v,"value %d from writer %d",i,id);
    MDB_val K={strlen(k),k},V={strlen(v)+1,v}; E(mdb_put(t,d,&K,&V,0)); E(mdb_txn_commit(t)); }
  mdb_env_close(e); }
static size_t count(void){ MDB_env*e=open_env(); MDB_txn*t; MDB_dbi d; MDB_stat st;
  E(mdb_txn_begin(e,NULL,MDB_RDONLY,&t)); E(mdb_dbi_open(t,NULL,0,&d)); E(mdb_stat(t,d,&st)); mdb_txn_abort(t); mdb_env_close(e); return st.ms_entries; }
int main(void){
  system("rm -rf sdb && mkdir sdb");
  pid_t p[4]; for(int i=0;i<4;i++){ if(!(p[i]=fork())){ writer(i,500); _exit(0);} }
  int ok=1; for(int i=0;i<4;i++){ int s; waitpid(p[i],&s,0); ok&=WIFEXITED(s)&&!WEXITSTATUS(s); }
  size_t c=count(); printf("4 concurrent writer processes x 500 commits: %s, entries=%zu (expect 2000)\n", ok&&c==2000?"PASS":"FAIL", c);
  /* crash a writer mid-transaction while it holds the write mutex */
  fflush(stdout); pid_t k=fork(); if(!k){ MDB_env*e=open_env(); MDB_txn*t; E(mdb_txn_begin(e,NULL,0,&t)); pause(); }
  usleep(300000); kill(k,SIGKILL); waitpid(k,NULL,0);
  pid_t r=fork(); if(!r){ writer(9,10); _exit(0);} int s; waitpid(r,&s,0);
  c=count(); printf("writer killed -9 holding write lock, then new writer: %s, entries=%zu (expect 2010)\n", WIFEXITED(s)&&!WEXITSTATUS(s)&&c==2010?"PASS":"FAIL", c);
  return 0; }
