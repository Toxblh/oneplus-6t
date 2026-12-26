/* Replay the video AF of camera-ppp patch 0024 without a camera. See docs/camera-video.md.
 * Include the implementation to call the same static focus_step as run().
 * All device I/O reachable from this test is simulated. */
#include "camera-private.h"

static int grid_pending, motor_writes;

static int fake_ioctl(int fd, unsigned long op, void *arg)
{
    if (op == VIDIOC_DQBUF) {
        if (!grid_pending) {
            errno = EAGAIN;
            return -1;
        }
        struct v4l2_buffer *buf = arg;
        buf->index = 0;
        buf->sequence = 1;
        struct timespec now; /* 0036 keeps a grid only while it belongs to the picture */
        clock_gettime(CLOCK_BOOTTIME, &now);
        buf->timestamp.tv_sec = now.tv_sec;
        buf->timestamp.tv_usec = now.tv_nsec / 1000;
        buf->m.planes[0].bytesused = 970;
        grid_pending = 0;
        return 0;
    }
    if (op == VIDIOC_QBUF)
        return 0;
    if (op == VIDIOC_S_CTRL && ((struct v4l2_control *)arg)->id == V4L2_CID_FOCUS_ABSOLUTE) {
        motor_writes++;
        printf(" %d", ((struct v4l2_control *)arg)->value);
        return 0;
    }
    g_error("Unexpected ioctl %lu on %d", op, fd);
}

#define ioctl fake_ioctl
#include "camera.c"
/* The two translation units have private functions with the same names. */
#define take phase_take
#define by_value phase_by_value
#include "phase.c"
#undef by_value
#undef take
#undef ioctl

static void replay(const char *name, gboolean subject, int confidence, int ticks)
{
    guint8 data[BYTES];
    memset(data, 0x55, sizeof data);
    data[0] = 1;
    data[1] = 0x15;
    /* Four central cells see the subject in focus. The background has phase +20. */
    for (int y = 4; y <= 8; ++y) {
        for (int x = 6; x <= 10; ++x) {
            int central = (x == 7 || x == 8) && (y == 5 || y == 6);
            int phase = central && subject ? 0 : 20;
            guint8 *e = data + 5 * (2 + y * CX + x);
            e[0] = confidence >> 3;
            e[1] = ((confidence & 7) << 5) | (phase >> 6);
            e[2] = (phase & 63) << 2;
            e[3] = 0;
        }
    }
    Phase grid = { .fd = -1, .map = {data}, .len = {sizeof data} };
    const Film mode = { .m = {.camss = TRUE, .fscale = 2}, .fps = 30 };
    PppCamera c = { .film = &mode, .m = &mode.m, .phase = &grid, .lfd = 100,
                    .fpos = 240, .slope = PD_STEP, .fstate = PPP_FOCUS_LOCKED,
                    .roix = .5f, .roiy = .5f, .rolling = TRUE };
    /* Only one successful DQBUF. A missing phase must not start a contrast scan
     * in this test, which has no RAW image. follow() skips it during AE settle. */
    c.settle = 1;
    grid_pending = 1;
    motor_writes = 0;
    printf("%s  DAC 480", name);
    for (int i = 0; i < ticks; ++i) {
#ifndef PPP_BEFORE_0036
        ppp_phase_drain(&c);
#endif
        focus_step(&c, &(Buf){0});
    }
    printf("  writes=%d logical=%d q=%.3f\n", motor_writes, c.fpos, c.pdconf);
}

int main(void)
{
    replay("subject+background", TRUE, 100, 1);
    replay("weak uniform grid ", FALSE, 1, 1);
    replay("one grid, 7 ticks ", FALSE, 100, 7);
    return 0;
}
