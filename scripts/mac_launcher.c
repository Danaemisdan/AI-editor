#include <dirent.h>
#include <dlfcn.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

typedef int (*py_bytes_main_fn)(int argc, char **argv);

static int is_regular_file(const char *path) {
    struct stat st;
    return (path && path[0] && stat(path, &st) == 0 && S_ISREG(st.st_mode));
}

static int is_executable(const char *path) {
    return (is_regular_file(path) && access(path, X_OK) == 0);
}

static void find_venv_pyver(const char *venv_dir, char *out_ver, size_t ver_sz, char *out_sp, size_t sp_sz) {
    out_ver[0] = '\0';
    out_sp[0] = '\0';
    if (!venv_dir || !venv_dir[0]) return;
    char lib_dir[PATH_MAX];
    snprintf(lib_dir, sizeof(lib_dir), "%s/lib", venv_dir);
    DIR *dp = opendir(lib_dir);
    if (!dp) return;
    struct dirent *de;
    while ((de = readdir(dp)) != NULL) {
        if (strncmp(de->d_name, "python3.", 8) == 0) {
            char cand_sp[PATH_MAX];
            snprintf(cand_sp, sizeof(cand_sp), "%s/%s/site-packages", lib_dir, de->d_name);
            struct stat st;
            if (stat(cand_sp, &st) == 0 && S_ISDIR(st.st_mode)) {
                snprintf(out_ver, ver_sz, "%s", de->d_name + 6); // e.g. "3.13"
                snprintf(out_sp, sp_sz, "%s", cand_sp);
                break;
            }
        }
    }
    closedir(dp);
}

static void read_pyvenv_home(const char *venv_dir, char *out_home, size_t home_sz) {
    out_home[0] = '\0';
    if (!venv_dir || !venv_dir[0]) return;
    char cfg_p[PATH_MAX];
    snprintf(cfg_p, sizeof(cfg_p), "%s/pyvenv.cfg", venv_dir);
    FILE *fp = fopen(cfg_p, "r");
    if (!fp) return;
    char line[PATH_MAX];
    while (fgets(line, sizeof(line), fp)) {
        if (strncmp(line, "home", 4) == 0) {
            char *eq = strchr(line, '=');
            if (eq) {
                eq++;
                while (*eq == ' ' || *eq == '\t') eq++;
                size_t len = strlen(eq);
                while (len > 0 && (eq[len - 1] == '\n' || eq[len - 1] == '\r' || eq[len - 1] == ' ')) {
                    eq[--len] = '\0';
                }
                snprintf(out_home, home_sz, "%s", eq);
                break;
            }
        }
    }
    fclose(fp);
}

static const char *resolve_libpython(const char *req_ver, const char *venv_home, char *buf, size_t buf_sz) {
    // 1. Check framework/dylib relative to venv home first (exact Python version that created .venv)
    if (venv_home && venv_home[0]) {
        snprintf(buf, buf_sz, "%s/../Python", venv_home);
        if (is_regular_file(buf)) return buf;
        if (req_ver && req_ver[0]) {
            snprintf(buf, buf_sz, "%s/../lib/libpython%s.dylib", venv_home, req_ver);
            if (is_regular_file(buf)) return buf;
        }
    }

    // 2. If venv version known, match exact version across Framework / Homebrew paths
    const char *prefixes[] = {
        "/Library/Frameworks/Python.framework/Versions",
        "/opt/homebrew/Frameworks/Python.framework/Versions",
        "/usr/local/Frameworks/Python.framework/Versions",
        NULL
    };
    if (req_ver && req_ver[0]) {
        for (int i = 0; prefixes[i] != NULL; i++) {
            snprintf(buf, buf_sz, "%s/%s/Python", prefixes[i], req_ver);
            if (is_regular_file(buf)) return buf;
        }
    }

    // 3. Otherwise scan modern Python versions cleanly
    const char *vers[] = {"3.14", "3.13", "3.12", "3.11", NULL};
    for (int v = 0; vers[v] != NULL; v++) {
        for (int i = 0; prefixes[i] != NULL; i++) {
            snprintf(buf, buf_sz, "%s/%s/Python", prefixes[i], vers[v]);
            if (is_regular_file(buf)) return buf;
        }
    }
    return NULL;
}

static void prepend_pythonpath(const char *dir) {
    if (!dir || !dir[0]) return;
    const char *old_pp = getenv("PYTHONPATH");
    if (old_pp && old_pp[0]) {
        char combined[16384];
        snprintf(combined, sizeof(combined), "%s:%s", dir, old_pp);
        setenv("PYTHONPATH", combined, 1);
    } else {
        setenv("PYTHONPATH", dir, 1);
    }
}

int main(int argc, char *argv[]) {
    char exe_path[PATH_MAX];
    uint32_t size = sizeof(exe_path);
    if (_NSGetExecutablePath(exe_path, &size) != 0) return 1;

    char real_exe[PATH_MAX];
    if (!realpath(exe_path, real_exe)) {
        strncpy(real_exe, exe_path, sizeof(real_exe) - 1);
        real_exe[sizeof(real_exe) - 1] = '\0';
    }

    // Derive Contents/Resources from Contents/MacOS/CineCut Studio
    char contents_dir[PATH_MAX];
    strncpy(contents_dir, real_exe, sizeof(contents_dir) - 1);
    contents_dir[sizeof(contents_dir) - 1] = '\0';
    char *slash = strrchr(contents_dir, '/');
    if (slash) *slash = '\0';
    slash = strrchr(contents_dir, '/');
    if (slash) *slash = '\0';

    char res_dir[PATH_MAX];
    snprintf(res_dir, sizeof(res_dir), "%s/Resources", contents_dir);

    int py_passthrough = (argc > 1 && strcmp(argv[1], "--py") == 0);
    if (!py_passthrough) {
        if (chdir(res_dir) != 0) return 1;
    }

    setenv("PATH", "/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/3.14/bin:/Library/Frameworks/Python.framework/Versions/3.13/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin:/usr/bin:/bin", 1);
    setenv("CINECUT_HOST_BINARY", real_exe, 1);
    setenv("CINECUT_BUNDLE_RESOURCES", res_dir, 1);

    char user_venv[PATH_MAX];
    user_venv[0] = '\0';
    const char *home = getenv("HOME");
    if (home && home[0]) {
        snprintf(user_venv, sizeof(user_venv), "%s/Library/Application Support/CineCut Studio/.venv", home);
    }

    char active_venv[PATH_MAX];
    active_venv[0] = '\0';
    char req_ver[32];
    char venv_sp[PATH_MAX];
    if (user_venv[0]) {
        find_venv_pyver(user_venv, req_ver, sizeof(req_ver), venv_sp, sizeof(venv_sp));
        if (venv_sp[0]) snprintf(active_venv, sizeof(active_venv), "%s", user_venv);
    }
    if (!active_venv[0]) {
        char local_venv[PATH_MAX];
        snprintf(local_venv, sizeof(local_venv), "%s/.venv", res_dir);
        find_venv_pyver(local_venv, req_ver, sizeof(req_ver), venv_sp, sizeof(venv_sp));
        if (venv_sp[0]) snprintf(active_venv, sizeof(active_venv), "%s", local_venv);
    }

    char venv_home[PATH_MAX];
    venv_home[0] = '\0';
    if (active_venv[0]) {
        read_pyvenv_home(active_venv, venv_home, sizeof(venv_home));
        setenv("VIRTUAL_ENV", active_venv, 1);
    }

    // Run libpython IN-PROCESS inside CineCut Studio so macOS Dock, Menu Bar, and Privacy TCC prompts always say "CineCut Studio" (never "Python")
    char libpy_buf[PATH_MAX];
    const char *libpy = resolve_libpython(req_ver, venv_home, libpy_buf, sizeof(libpy_buf));
    if (libpy) {
        void *handle = dlopen(libpy, RTLD_GLOBAL | RTLD_LAZY);
        if (handle) {
            py_bytes_main_fn py_bytes_main = (py_bytes_main_fn)dlsym(handle, "Py_BytesMain");
            if (py_bytes_main) {
                if (venv_sp[0]) prepend_pythonpath(venv_sp);
                if (!py_passthrough) {
                    prepend_pythonpath(res_dir);
                } else {
                    char cwd_buf[PATH_MAX];
                    if (getcwd(cwd_buf, sizeof(cwd_buf))) prepend_pythonpath(cwd_buf);
                }

                if (py_passthrough) {
                    int n_args = argc - 1; // keep argv[0] = real_exe, skip "--py"
                    char **py_argv = (char **)calloc((size_t)(n_args + 1), sizeof(char *));
                    py_argv[0] = real_exe;
                    for (int i = 2; i < argc; i++) py_argv[i - 1] = argv[i];
                    return py_bytes_main(n_args, py_argv);
                } else {
                    int n_args = argc + 1;
                    char **py_argv = (char **)calloc((size_t)(n_args + 1), sizeof(char *));
                    py_argv[0] = real_exe;
                    py_argv[1] = "desktop_app/launcher.py";
                    for (int i = 1; i < argc; i++) py_argv[i + 1] = argv[i];
                    return py_bytes_main(n_args, py_argv);
                }
            }
        }
    }

    // Fallback to external Python binary only if dlopen unavailable
    char venv_py[PATH_MAX];
    if (active_venv[0]) {
        snprintf(venv_py, sizeof(venv_py), "%s/bin/python", active_venv);
    } else {
        venv_py[0] = '\0';
    }
    const char *candidates[] = {
        venv_py[0] ? venv_py : ".venv/bin/python",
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

    if (py_passthrough) {
        char **new_argv = (char **)calloc((size_t)argc, sizeof(char *));
        new_argv[0] = (char *)py;
        for (int i = 2; i < argc; i++) new_argv[i - 1] = argv[i];
        execv(py, new_argv);
        return 1;
    }
    char **new_argv = (char **)calloc((size_t)(argc + 2), sizeof(char *));
    new_argv[0] = (char *)py;
    new_argv[1] = "desktop_app/launcher.py";
    for (int i = 1; i < argc; i++) new_argv[i + 1] = argv[i];
    execv(py, new_argv);
    return 1;
}
