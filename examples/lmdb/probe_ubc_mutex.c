#include <stdio.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <string.h>
#include <pthread.h>
int main(void){
  int fd=open("/tmp/qnx_probe_coh.bin",O_RDWR|O_CREAT|O_TRUNC,0644); ftruncate(fd,8192);
  char*p=mmap(NULL,8192,PROT_READ,MAP_SHARED,fd,0);
  pwrite(fd,"HELLO",5,4096);
  int r=msync(p+4096,4096,MS_INVALIDATE);
  printf("after msync(MS_INVALIDATE) rc=%d visible: %s\n", r, memcmp(p+4096,"HELLO",5)==0?"yes":"NO");
  pwrite(fd,"WORLD",5,4096+100); fsync(fd);
  printf("after fsync only visible: %s\n", memcmp(p+4196,"WORLD",5)==0?"yes":"NO");
  int lf=open("/tmp/qnx_probe_lock.bin",O_RDWR|O_CREAT,0644); ftruncate(lf,4096);
  pthread_mutex_t*m=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,lf,0);
  pthread_mutexattr_t a; pthread_mutexattr_init(&a); pthread_mutexattr_setpshared(&a,PTHREAD_PROCESS_SHARED);
  pthread_mutexattr_setrobust(&a,PTHREAD_MUTEX_ROBUST);
  int r1=pthread_mutex_init(m,&a);
  int d=pthread_mutex_destroy(m); int r2=pthread_mutex_init(m,&a);
  printf("init=%s destroy=%s init-after-destroy=%s\n",strerror(r1),strerror(d),strerror(r2));
  memset(m,0,sizeof *m); int r3=pthread_mutex_init(m,&a);
  printf("init-after-memset=%s\n",strerror(r3));
  return 0;}
