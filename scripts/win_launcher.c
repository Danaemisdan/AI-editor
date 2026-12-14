#include <windows.h>
#include <shellapi.h>
#include <shlobj.h>
#include <stdio.h>
#include <stdlib.h>
#include <wchar.h>

typedef int (*py_main_fn)(int argc, wchar_t **argv);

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

    if (!py_passthrough) {
        if (!SetCurrentDirectoryW(internal_dir)) {
            MessageBoxW(NULL, L"Could not locate CineCut Studio internal runtime (_internal).", L"CineCut Studio", MB_ICONERROR | MB_OK);
            return 1;
        }
    }

    SetEnvironmentVariableW(L"CINECUT_HOST_BINARY", full_exe);
    SetEnvironmentVariableW(L"CINECUT_BUNDLE_RESOURCES", internal_dir);

    // Prepend python_embed & DLLs to PATH so bundled VC++/Python/WebView2 DLLs always resolve cleanly
    wchar_t embed_dir[MAX_PATH];
    _snwprintf(embed_dir, MAX_PATH, L"%ls\\python_embed", internal_dir);
    wchar_t path_prefix[MAX_PATH * 3];
    _snwprintf(path_prefix, MAX_PATH * 3, L"%ls;%ls\\DLLs", embed_dir, embed_dir);
    prepend_env_w(L"PATH", path_prefix, L';');

    // Run bundled python3XX.dll IN-PROCESS inside CineCut Studio.exe (Task Manager & OS dialogs always show "CineCut Studio", never "pythonw.exe")
    wchar_t py_dll[MAX_PATH];
    if (find_embed_py_dll(embed_dir, py_dll, MAX_PATH)) {
        SetDllDirectoryW(embed_dir);
        SetEnvironmentVariableW(L"PYTHONHOME", embed_dir);
        wchar_t pp_prefix[MAX_PATH * 4];
        wchar_t cwd_buf[MAX_PATH] = L"";
        GetCurrentDirectoryW(MAX_PATH, cwd_buf);
        _snwprintf(pp_prefix, MAX_PATH * 4, L"%ls;%ls;%ls\\Lib;%ls\\Lib\\site-packages", cwd_buf[0] ? cwd_buf : internal_dir, internal_dir, embed_dir, embed_dir);
        prepend_env_w(L"PYTHONPATH", pp_prefix, L';');

        HMODULE hPy = LoadLibraryW(py_dll);
        if (hPy) {
            py_main_fn py_main = (py_main_fn)GetProcAddress(hPy, "Py_Main");
            if (py_main) {
                if (py_passthrough) {
                    int n = wargc - 1;
                    wchar_t **args = (wchar_t **)calloc((size_t)(n + 1), sizeof(wchar_t *));
                    args[0] = full_exe;
                    for (int i = 2; i < wargc; i++) args[i - 1] = wargv[i];
                    return py_main(n, args);
                } else {
                    int n = wargc + 1;
                    wchar_t **args = (wchar_t **)calloc((size_t)(n + 1), sizeof(wchar_t *));
                    args[0] = full_exe;
                    args[1] = L"desktop_app\\launcher.py";
                    for (int i = 1; i < wargc; i++) args[i + 1] = wargv[i];
                    return py_main(n, args);
                }
            }
        }
    }

    // Fallback to external Python binary when running outside full bundled package
    wchar_t py_cmd[MAX_PATH * 3];
    wchar_t embed_py[MAX_PATH];
    wchar_t venv_py[MAX_PATH];
    wchar_t local_venv_py[MAX_PATH];
    wchar_t local_app[MAX_PATH];
    int has_ready_env = 0;

    _snwprintf(embed_py, MAX_PATH, L"%ls\\python_embed\\pythonw.exe", internal_dir);
    _snwprintf(venv_py, MAX_PATH, L"%ls\\.venv\\Scripts\\pythonw.exe", internal_dir);
    local_venv_py[0] = L'\0';
    if (SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA, NULL, 0, local_app) == S_OK) {
        _snwprintf(local_venv_py, MAX_PATH, L"%ls\\CineCut Studio\\.venv\\Scripts\\pythonw.exe", local_app);
    }

    if (file_exists_w(embed_py)) {
        _snwprintf(py_cmd, MAX_PATH * 3, L"\"%ls\" desktop_app\\launcher.py", embed_py);
        has_ready_env = 1;
    } else if (local_venv_py[0] && file_exists_w(local_venv_py)) {
        _snwprintf(py_cmd, MAX_PATH * 3, L"\"%ls\" desktop_app\\launcher.py", local_venv_py);
        has_ready_env = 1;
    } else if (file_exists_w(venv_py)) {
        _snwprintf(py_cmd, MAX_PATH * 3, L"\"%ls\" desktop_app\\launcher.py", venv_py);
        has_ready_env = 1;
    } else {
        wchar_t buf[MAX_PATH];
        if (SearchPathW(NULL, L"py.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(py_cmd, MAX_PATH * 3, L"\"%ls\" -3 desktop_app\\launcher.py", buf);
        } else if (SearchPathW(NULL, L"python.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(py_cmd, MAX_PATH * 3, L"\"%ls\" desktop_app\\launcher.py", buf);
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

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    DWORD cflags = has_ready_env ? CREATE_NO_WINDOW : 0;
    if (!CreateProcessW(NULL, py_cmd, NULL, NULL, FALSE, cflags, NULL, internal_dir, &si, &pi)) {
        wchar_t err_msg[512];
        _snwprintf(err_msg, 512, L"Failed to launch CineCut Studio runtime (WinError %lu).", GetLastError());
        MessageBoxW(NULL, err_msg, L"CineCut Studio", MB_ICONERROR | MB_OK);
        return 1;
    }
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}
