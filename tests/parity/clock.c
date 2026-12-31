// Test-only wall clock for the calendar driver. Leave gettimeofday and
// CLOCK_MONOTONIC alone so pulses, delays and deadlines keep running.
#include <sys/stat.h>
#include <time.h>

time_t time(time_t *result)
{
    struct stat clock;
    if (stat("clock", &clock) != 0)
        return (time_t) -1;
    if (result)
        *result = clock.st_mtime;
    return clock.st_mtime;
}
