/* platform/sdl/settings.c: a save that can't be written whole (here the file size limit, standing in for a full disk)
 * keeps settings.ini as it was, and leaves no .new beside it; a save that can be written replaces it.
 *   cc -I runtime $(sdl2-config --cflags) tests/settings_save_test.c platform/sdl/settings.c runtime/app_spec.c $(sdl2-config --libs) */
#include <assert.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../platform/sdl/app.h"

static long size_of(const char *p) { struct stat st; return stat(p, &st) ? -1 : (long)st.st_size; }
int main(void)
{
    unsetenv("DS_TEST");                                                  /* (test runs keep settings in memory) */
    char dir[] = "/tmp/tp-settings-XXXXXX"; assert(mkdtemp(dir));
    char ini[256], tmp[300]; snprintf(ini, sizeof ini, "%s/settings.ini", dir); snprintf(tmp, sizeof tmp, "%s.new", ini);
    settings_load(ini);
    settings_set("Speed", 2);                                             /* written whole */
    long whole = size_of(ini); assert(whole > 200 && settings_get("Speed") == 2);
    struct rlimit was, small; assert(!getrlimit(RLIMIT_FSIZE, &was)); small = was; small.rlim_cur = 100;
    signal(SIGXFSZ, SIG_IGN); assert(!setrlimit(RLIMIT_FSIZE, &small));
    settings_set("Speed", 3);                                             /* can't be written whole */
    assert(!setrlimit(RLIMIT_FSIZE, &was));
    assert(size_of(ini) == whole && size_of(tmp) == -1);                  /* the old file, nothing beside it */
    FILE *f = fopen(ini, "r"); char line[256]; int found = 0;
    while (f && fgets(line, sizeof line, f)) if (!strncmp(line, "Speed = 2", 9)) found = 1;
    assert(f && found); fclose(f);
    settings_set("Speed", 4); assert(size_of(ini) == whole);              /* room again: saved */
    settings_load(ini); assert(settings_get("Speed") == 4);
    assert(!unlink(ini) && !rmdir(dir));
    puts("settings_save: a cut-off save keeps settings.ini; a whole one replaces it");
    return 0;
}
