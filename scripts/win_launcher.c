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

    // Prefer bundled isolated .venv pythonw/python if already initialized
    wchar_t py_cmd[MAX_PATH * 2];
    wchar_t venv_py[MAX_PATH];
    _snwprintf(venv_py, MAX_PATH, L"%ls\\.venv\\Scripts\\pythonw.exe", internal_dir);
    if (file_exists_w(venv_py)) {
        _snwprintf(py_cmd, MAX_PATH * 2, L"\"%ls\" desktop_app\\launcher.py", venv_py);
    } else {
        // Resolve system Python 3 (py -3 or python.exe on PATH)
        wchar_t buf[MAX_PATH];
        if (SearchPathW(NULL, L"py.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(py_cmd, MAX_PATH * 2, L"\"%ls\" -3 desktop_app\\launcher.py", buf);
        } else if (SearchPathW(NULL, L"python.exe", NULL, MAX_PATH, buf, NULL) > 0) {
            _snwprintf(py_cmd, MAX_PATH * 2, L"\"%ls\" desktop_app\\launcher.py", buf);
        } else {
            int ans = MessageBoxW(
                NULL,
                L"CineCut Studio requires Python 3.11+ (Windows x64) for first-time setup.\n\nClick OK to open python.org/downloads/windows.",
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

    if (!CreateProcessW(NULL, py_cmd, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, internal_dir, &si, &pi)) {
        MessageBoxW(NULL, L"Failed to launch CineCut Studio runtime.", L"CineCut Studio", MB_ICONERROR | MB_OK);
        return 1;
    }
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);
    return 0;
}
