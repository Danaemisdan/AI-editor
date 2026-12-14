#include <windows.h>
#include <shlobj.h>
#include <stdio.h>
#include <wchar.h>

static int file_exists_w(const wchar_t *p) {
    DWORD a = GetFileAttributesW(p);
    return (a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY));
}

int WINAPI wWinMain(HINSTANCE hInst, HINSTANCE hPrev, PWSTR lpCmd, int nShow) {
    wchar_t exe_path[MAX_PATH];
    GetModuleFileNameW(NULL, exe_path, MAX_PATH);
    wchar_t *slash = wcsrchr(exe_path, L'\\');
    if (slash) *slash = L'\0';

    wchar_t internal_dir[MAX_PATH];
    _snwprintf(internal_dir, MAX_PATH, L"%ls\\_internal", exe_path);
    if (!SetCurrentDirectoryW(internal_dir)) {
        MessageBoxW(NULL, L"Could not locate CineCut Studio internal runtime (_internal).", L"CineCut Studio", MB_ICONERROR | MB_OK);
        return 1;
    }

    // 1. Prefer bundled standalone Python inside _internal\python_embed (zero-install Windows release)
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
        // Resolve system Python 3 (py -3 or python.exe on PATH)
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

    // Prepend python_embed & DLLs to PATH so bundled VC++/Python/WebView2 DLLs always resolve cleanly
    wchar_t cur_path[16384] = L"";
    GetEnvironmentVariableW(L"PATH", cur_path, 16384);
    wchar_t new_path[24576];
    _snwprintf(new_path, 24576, L"%ls\\python_embed;%ls\\python_embed\\DLLs;%ls", internal_dir, internal_dir, cur_path);
    SetEnvironmentVariableW(L"PATH", new_path);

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
