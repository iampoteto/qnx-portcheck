#include <stdio.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>
int main(void){
  int fd=open("/tmp/mm.bin",O_RDWR|O_CREAT|O_TRUNC,0644);
  void*p=mmap(NULL,1<<20,PROT_READ,MAP_SHARED,fd,0);
  printf("empty file, map 1MB: %s\n", p==MAP_FAILED?strerror(errno):"ok");
  ftruncate(fd,4096);
  p=mmap(NULL,1<<20,PROT_READ,MAP_SHARED,fd,0);
  printf("4KB file, map 1MB: %s\n", p==MAP_FAILED?strerror(errno):"ok");
  ftruncate(fd,1<<20);
  p=mmap(NULL,1<<20,PROT_READ,MAP_SHARED,fd,0);
  printf("1MB file, map 1MB: %s\n", p==MAP_FAILED?strerror(errno):"ok");
  return 0;}
