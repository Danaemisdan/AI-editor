#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int is_executable(const char *path) {
    struct stat st;
    return (stat(path, &st) == 0 && S_ISREG(st.st_mode) && access(path, X_OK) == 0);
}

int main(int argc, char *argv[]) {
    char exe_path[PATH_MAX];
    uint32_t size = sizeof(exe_path);
    if (_NSGetExecutablePath(exe_path, &size) != 0) return 1;

    char real_exe[PATH_MAX];
    if (!realpath(exe_path, real_exe)) strncpy(real_exe, exe_path, sizeof(real_exe) - 1);

    // Exe is inside CineCut Studio.app/Contents/MacOS/CineCut Studio
    char *slash = strrchr(real_exe, '/');
    if (slash) *slash = '\0'; // .../Contents/MacOS
    slash = strrchr(real_exe, '/');
    if (slash) *slash = '\0'; // .../Contents

    char res_dir[PATH_MAX];
    snprintf(res_dir, sizeof(res_dir), "%s/Resources", real_exe);
    if (chdir(res_dir) != 0) return 1;

    // Strip quarantine attribute cleanly if macOS set it on downloaded archive
    setenv("PATH", "/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/bin:/bin", 1);

    char user_venv[PATH_MAX];
    const char *home = getenv("HOME");
    if (home) {
        snprintf(user_venv, sizeof(user_venv), "%s/Library/Application Support/CineCut Studio/.venv/bin/python", home);
    } else {
        user_venv[0] = '\0';
    }

    const char *candidates[] = {
        user_venv[0] ? user_venv : ".venv/bin/python",
        ".venv/bin/python",
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
        "/usr/bin/python3",
        NULL
    };

    const char *py = NULL;
    for (int i = 0; candidates[i] != NULL; i++) {
        if (is_executable(candidates[i])) {
            py = candidates[i];
            break;
        }
    }

    if (!py) {
        system("osascript -e 'display dialog \"CineCut Studio requires Python 3.11+ on macOS. Click OK to open the official Python download page.\" buttons {\"Cancel\", \"Download Python\"} default button 2' >/dev/null 2>&1 && open https://www.python.org/downloads/macos/");
        return 1;
    }

    char *new_argv[argc + 2];
    new_argv[0] = (char *)py;
    new_argv[1] = "desktop_app/launcher.py";
    for (int i = 1; i < argc; i++) {
        new_argv[i + 1] = argv[i];
    }
    new_argv[argc + 1] = NULL;
    execv(py, new_argv);
    return 1;
}
