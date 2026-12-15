#include <windows.h>
#include <ole2.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

typedef int (*py_main_fn)(int argc, wchar_t **argv);

static void log_host_msg_w(const wchar_t *msg) {
    wchar_t local_app[MAX_PATH];
    if (SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, local_app) != S_OK) return;
    wchar_t dir[MAX_PATH];
    _snwprintf(dir, MAX_PATH, L"%ls\\CineCut Studio\\logs", local_app);
    CreateDirectoryW(local_app, NULL);
    wchar_t app_root[MAX_PATH];
    _snwprintf(app_root, MAX_PATH, L"%ls\\CineCut Studio", local_app);
    CreateDirectoryW(app_root, NULL);
    CreateDirectoryW(dir, NULL);
    wchar_t path[MAX_PATH];
    _snwprintf(path, MAX_PATH, L"%ls\\win_host.log", dir);
    FILE *fp = _wfopen(path, L"a+, ccs=UTF-8");
    if (fp) {
        fwprintf(fp, L"%ls\n", msg);
        fclose(fp);
    }
}

static void read_boot_error_tail_w(wchar_t *out, size_t max_chars) {
    out[0] = L'\0';
    wchar_t local_app[MAX_PATH];
    if (SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, local_app) != S_OK) return;
    const wchar_t *files[2] = { L"crash.log", L"launcher_boot.log" };
    for (int i = 0; i < 2; i++) {
        wchar_t path[MAX_PATH];
        _snwprintf(path, MAX_PATH, L"%ls\\CineCut Studio\\logs\\%ls", local_app, files[i]);
        FILE *fp = _wfopen(path, L"rb");
        if (!fp) continue;
        fseek(fp, 0, SEEK_END);
        long sz = ftell(fp);
        if (sz > 0) {
            long take = sz > 360 ? 360 : sz;
            fseek(fp, sz - take, SEEK_SET);
            char raw[361];
            size_t n = fread(raw, 1, (size_t)take, fp);
            raw[n] = '\0';
            MultiByteToWideChar(CP_UTF8, 0, raw, -1, out, (int)max_chars);
            fclose(fp);
            if (out[0]) return;
        }
        fclose(fp);
    }
}

static int file_exists_w(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return (a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY));
}

static int find_embed_py_dll(const wchar_t *embed_dir, wchar_t *out_dll, size_t max_len) {
    wchar_t pattern[MAX_PATH];
    WIN32_FIND_DATAW fd;
    _snwprintf(pattern, MAX_PATH, L"%ls\\python3*.dll", embed_dir);
    HANDLE h = FindFirstFileW(pattern, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    int found = 0;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && wcsicmp(fd.cFileName, L"python3.dll") != 0) {
            _snwprintf(out_dll, max_len, L"%ls\\%ls", embed_dir, fd.cFileName);
            found = 1;
            break;
        }
    } while (FindNextFileW(h, &fd));
    FindClose(h);
    return found;
}

static void prepend_env_w(const wchar_t *var_name, const wchar_t *prefix, wchar_t sep) {
    wchar_t cur[16384] = L"";
    GetEnvironmentVariableW(var_name, cur, 16384);
    wchar_t merged[24576];
    if (cur[0]) {
        _snwprintf(merged, 24576, L"%ls%lc%ls", prefix, sep, cur);
    } else {
        _snwprintf(merged, 24576, L"%ls", prefix);
    }
    SetEnvironmentVariableW(var_name, merged);
}

int WINAPI wWinMain(HINSTANCE hInst, HINSTANCE hPrev, PWSTR lpCmd, int nShow) {
    wchar_t full_exe[MAX_PATH];
    GetModuleFileNameW(NULL, full_exe, MAX_PATH);

    wchar_t exe_dir[MAX_PATH];
    wcsncpy(exe_dir, full_exe, MAX_PATH - 1);
    exe_dir[MAX_PATH - 1] = L'\0';
    wchar_t *slash = wcsrchr(exe_dir, L'\\');
    if (slash) *slash = L'\0';

    wchar_t internal_dir[MAX_PATH];
    _snwprintf(internal_dir, MAX_PATH, L"%ls\\_internal", exe_dir);

    int wargc = 0;
    wchar_t **wargv = CommandLineToArgvW(GetCommandLineW(), &wargc);
    int py_passthrough = (wargv && wargc > 1 && wcscmp(wargv[1], L"--py") == 0);
    int is_launcher_flag = (
        wargc > 1 && (
            wcscmp(wargv[1], L"--skip-update") == 0 ||
            wcscmp(wargv[1], L"--update-only") == 0 ||
            wcscmp(wargv[1], L"--no-gui") == 0 ||
            wcscmp(wargv[1], L"--reexec") == 0
        )
    );
    int is_raw_python = (!py_passthrough && wargc > 1 && !is_launcher_flag);
    int is_launcher_mode = (!py_passthrough && !is_raw_python);
    int is_update_only = 0;
    int is_reexec_wait = 0;
    for (int i = 1; i < wargc; i++) {
        if (wcscmp(wargv[i], L"--update-only") == 0) is_update_only = 1;
        if (wcscmp(wargv[i], L"--skip-update") == 0 || wcscmp(wargv[i], L"--reexec") == 0) is_reexec_wait = 1;
    }

    HANDLE hSingleMutex = NULL;
    if (is_launcher_mode && !is_update_only) {
        hSingleMutex = CreateMutexW(NULL, FALSE, L"Local\\CineCutStudioGuiInstance");
        if (hSingleMutex != NULL) {
            DWORD wait_ms = is_reexec_wait ? 3000 : 0;
            DWORD wr = WaitForSingleObject(hSingleMutex, wait_ms);
            if (wr == WAIT_TIMEOUT) {
                HWND existing = FindWindowW(NULL, L"CineCut Studio");
                if (existing) {
                    ShowWindow(existing, SW_RESTORE);
                    SetForegroundWindow(existing);
                }
                CloseHandle(hSingleMutex);
                return 0;
            }
        }
    }

    if (is_launcher_mode) {
        if (!SetCurrentDirectoryW(internal_dir)) {
            if (hSingleMutex) { ReleaseMutex(hSingleMutex); CloseHandle(hSingleMutex); }
            MessageBoxW(NULL, L"Could not locate CineCut Studio internal runtime (_internal).", L"CineCut Studio", MB_ICONERROR | MB_OK);
            return 1;
        }
    }

    SetEnvironmentVariableW(L"CINECUT_HOST_BINARY", full_exe);
    SetEnvironmentVariableW(L"CINECUT_BUNDLE_RESOURCES", internal_dir);

    if (is_launcher_mode) {
        OleInitialize(NULL);
    }

    // Prepend python_embed, DLLs, and bundled native extension DLLs to PATH cleanly
    wchar_t embed_dir[MAX_PATH];
    _snwprintf(embed_dir, MAX_PATH, L"%ls\\python_embed", internal_dir);
    wchar_t path_prefix[MAX_PATH * 6];
    _snwprintf(
        path_prefix,
        MAX_PATH * 6,
        L"%ls;%ls\\DLLs;%ls\\Lib\\site-packages\\torch\\lib;%ls\\Lib\\site-packages\\cv2;%ls\\Lib\\site-packages\\ctranslate2",
        embed_dir, embed_dir, embed_dir, embed_dir, embed_dir
    );
    prepend_env_w(L"PATH", path_prefix, L';');

    // Run bundled python3XX.dll IN-PROCESS inside CineCut Studio.exe (keeps process identity branded),
    // with strict runtime isolation (no Anaconda/user site leakage) + pythonw fallback + log diagnostics.
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    wchar_t py_dll[MAX_PATH];
    if (find_embed_py_dll(embed_dir, py_dll, MAX_PATH)) {
        SetDllDirectoryW(embed_dir);
        SetEnvironmentVariableW(L"PYTHONHOME", embed_dir);
        wchar_t pp_prefix[MAX_PATH * 5];
        wchar_t cwd_buf[MAX_PATH] = L"";
        GetCurrentDirectoryW(MAX_PATH, cwd_buf);
        _snwprintf(
            pp_prefix,
            MAX_PATH * 5,
            L"%ls;%ls;%ls\\DLLs;%ls\\Lib;%ls\\Lib\\site-packages",
            cwd_buf[0] ? cwd_buf : internal_dir, internal_dir, embed_dir, embed_dir, embed_dir
        );
        SetEnvironmentVariableW(L"PYTHONPATH", pp_prefix);

        HMODULE hPy = LoadLibraryExW(py_dll, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
        if (!hPy) hPy = LoadLibraryW(py_dll);
        if (hPy) {
            py_main_fn py_main = (py_main_fn)GetProcAddress(hPy, "Py_Main");
            if (py_main) {
                if (py_passthrough) {
                    int n = wargc - 1;
                    wchar_t **args = (wchar_t **)calloc((size_t)(n + 1), sizeof(wchar_t *));
                    args[0] = full_exe;
                    for (int i = 2; i < wargc; i++) args[i - 1] = wargv[i];
                    return py_main(n, args);
                } else if (is_raw_python) {
                    wchar_t **args = (wchar_t **)calloc((size_t)(wargc + 1), sizeof(wchar_t *));
                    args[0] = full_exe;
                    for (int i = 1; i < wargc; i++) args[i] = wargv[i];
                    return py_main(wargc, args);
                } else {
                    int n = wargc + 1;
                    wchar_t **args = (wchar_t **)calloc((size_t)(n + 1), sizeof(wchar_t *));
                    args[0] = full_exe;
                    args[1] = L"desktop_app\\launcher.py";
                    for (int i = 1; i < wargc; i++) args[i + 1] = wargv[i];
                    int rc = py_main(n, args);
                    if (hSingleMutex) { ReleaseMutex(hSingleMutex); CloseHandle(hSingleMutex); hSingleMutex = NULL; }
                    if (rc == 0) return 0;
                    wchar_t logbuf[256];
                    _snwprintf(logbuf, 256, L"In-process Py_Main returned rc=%d; attempting pythonw fallback.", rc);
                    log_host_msg_w(logbuf);
                }
            } else {
                log_host_msg_w(L"GetProcAddress(Py_Main) returned NULL; attempting pythonw fallback.");
            }
        } else {
            wchar_t logbuf[256];
            _snwprintf(logbuf, 256, L"LoadLibraryExW(%ls) failed (WinError %lu); attempting pythonw fallback.", py_dll, GetLastError());
            log_host_msg_w(logbuf);
        }
    }

    // Fallback to external Python binary when running outside full bundled package
    wchar_t py_cmd[MAX_PATH * 4];
    wchar_t embed_py[MAX_PATH];
    wchar_t venv_py[MAX_PATH];
    wchar_t local_venv_py[MAX_PATH];
    wchar_t local_app[MAX_PATH];
    wchar_t selected_py[MAX_PATH + 8] = L"";
    int has_ready_env = 0;

    _snwprintf(embed_py, MAX_PATH, L"%ls\\python_embed\\pythonw.exe", internal_dir);
    _snwprintf(venv_py, MAX_PATH, L"%ls\\.venv\\Scripts\\pythonw.exe", internal_dir);
    local_venv_py[0] = L'\0';
    if (SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, local_app) == S_OK) {
        _snwprintf(local_venv_py, MAX_PATH, L"%ls\\CineCut Studio\\.venv\\Scripts\\pythonw.exe", local_app);
    }

    if (file_exists_w(embed_py)) {
        _snwprintf(selected_py, MAX_PATH + 8, L"\"%ls\"", embed_py);
        has_ready_env = 1;
    } else if (local_venv_py[0] && file_exists_w(local_venv_py)) {
        _snwprintf(selected_py, MAX_PATH + 8, L"\"%ls\"", local_venv_py);
        has_ready_env = 1;
    } else if (file_exists_w(venv_py)) {
        _snwprintf(selected_py, MAX_PATH + 8, L"\"%ls\"", venv_py);
        has_ready_env = 1;
    } else {
        wchar_t buf[MAX_PATH];
        if (SearchPathW(NULL, L"py.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(selected_py, MAX_PATH + 8, L"\"%ls\" -3", buf);
        } else if (SearchPathW(NULL, L"python.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(selected_py, MAX_PATH + 8, L"\"%ls\"", buf);
        } else {
            int ans = MessageBoxW(
                NULL,
                L"CineCut Studio requires Python 3.12 (Windows x64) on this build.\n\nClick OK to open python.org/downloads/windows.",
                L"CineCut Studio",
                MB_ICONINFORMATION | MB_OKCANCEL
            );
            if (ans == IDOK) {
                ShellExecuteW(NULL, L"open", L"https://www.python.org/downloads/windows/", NULL, NULL, SW_SHOWNORMAL);
            }
            return 1;
        }
    }

    if (is_launcher_mode) {
        _snwprintf(py_cmd, MAX_PATH * 4, L"%ls desktop_app\\launcher.py", selected_py);
        for (int i = 1; i < wargc; i++) {
            size_t cur_len = wcslen(py_cmd);
            if (cur_len + wcslen(wargv[i]) + 4 < MAX_PATH * 4) {
                _snwprintf(py_cmd + cur_len, MAX_PATH * 4 - cur_len, L" \"%ls\"", wargv[i]);
            }
        }
    } else {
        _snwprintf(py_cmd, MAX_PATH * 4, L"%ls", selected_py);
        int start_i = py_passthrough ? 2 : 1;
        for (int i = start_i; i < wargc; i++) {
            size_t cur_len = wcslen(py_cmd);
            if (cur_len + wcslen(wargv[i]) + 4 < MAX_PATH * 4) {
                _snwprintf(py_cmd + cur_len, MAX_PATH * 4 - cur_len, L" \"%ls\"", wargv[i]);
            }
        }
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    DWORD cflags = has_ready_env ? CREATE_NO_WINDOW : 0;
    if (!CreateProcessW(NULL, py_cmd, NULL, NULL, FALSE, cflags, NULL, is_launcher_mode ? internal_dir : NULL, &si, &pi)) {
        wchar_t err_msg[512];
        _snwprintf(err_msg, 512, L"Failed to launch CineCut Studio runtime (WinError %lu).", GetLastError());
        log_host_msg_w(err_msg);
        if (is_launcher_mode) MessageBoxW(NULL, err_msg, L"CineCut Studio", MB_ICONERROR | MB_OK);
        return 1;
    }
    if (!is_launcher_mode || is_update_only) {
        WaitForSingleObject(pi.hProcess, INFINITE);
        DWORD ec = 0;
        GetExitCodeProcess(pi.hProcess, &ec);
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
        return (int)ec;
    }
    if (is_launcher_mode) {
        DWORD wr = WaitForSingleObject(pi.hProcess, 2500);
        if (wr == WAIT_OBJECT_0) {
            DWORD ec = 0;
            GetExitCodeProcess(pi.hProcess, &ec);
            if (ec != 0) {
                wchar_t tail_buf[400];
                read_boot_error_tail_w(tail_buf, 400);
                wchar_t err_msg[1152];
                const wchar_t *hint = L"Check %LOCALAPPDATA%\\CineCut Studio\\logs for details.";
                if (ec == 0xC0000135 || ec == 0xC0000142) {
                    hint = L"A Windows system runtime DLL (Microsoft Visual C++ 2015-2022 x64 Redistributable or Windows Update UCRT) may be missing on this PC.";
                } else if (ec == 0xC000001D) {
                    hint = L"This PC's processor does not support an instruction required by a bundled native library (0xC000001D).";
                }
                if (tail_buf[0]) {
                    _snwprintf(
                        err_msg,
                        1152,
                        L"CineCut Studio exited unexpectedly during startup (Code 0x%08lX).\n\n%ls\n\nRecent log:\n%ls",
                        (unsigned long)ec,
                        hint,
                        tail_buf
                    );
                } else {
                    _snwprintf(
                        err_msg,
                        1152,
                        L"CineCut Studio exited unexpectedly during startup (Code 0x%08lX).\n\n%ls",
                        (unsigned long)ec,
                        hint
                    );
                }
                log_host_msg_w(err_msg);
                MessageBoxW(NULL, err_msg, L"CineCut Studio", MB_ICONERROR | MB_OK);
                CloseHandle(pi.hProcess);
                CloseHandle(pi.hThread);
                return (int)ec;
            }
        }
    }
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}
