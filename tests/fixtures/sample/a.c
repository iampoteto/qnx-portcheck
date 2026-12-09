#include <sys/epoll.h>
// epoll_wait in a comment must be ignored
int main(void) {
    int fd = epoll_create1(0);
    const char *p = "/proc/self/exe";
#ifdef __QNX__
    epoll_wait(fd, 0, 0, 0); /* guarded: ignored by default */
#endif
    return fd;
}
