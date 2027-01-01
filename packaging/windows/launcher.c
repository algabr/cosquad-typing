/* Cosquad Typing.exe: starts the app with the Python that came with it. */
#include <windows.h>
#include <shellapi.h>
#include <stdio.h>
#include <stdlib.h>

#define LONG_PATH 32768

int WINAPI wWinMain(HINSTANCE self, HINSTANCE before, PWSTR line, int show) {
    static wchar_t folder[LONG_PATH], python[LONG_PATH], script[LONG_PATH];
    (void)self, (void)before, (void)line, (void)show;
    GetModuleFileNameW(NULL, folder, LONG_PATH);
    wchar_t *end = wcsrchr(folder, L'\\');
    if (end) *end = 0;
    _snwprintf(python, LONG_PATH - 1, L"%ls\\runtime\\" PYTHON, folder);
    _snwprintf(script, LONG_PATH - 1, L"%ls\\app\\cosquad_typing.py", folder);
    HMODULE library = LoadLibraryExW(python, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
    int (*run)(int, wchar_t **) = library ? (int (*)(int, wchar_t **))(void *)GetProcAddress(library, "Py_Main") : NULL;
    int count = 0;
    wchar_t **given = CommandLineToArgvW(GetCommandLineW(), &count);
    wchar_t **args = calloc(count + 2, sizeof *args);
    if (!run || !given || !args) {
        MessageBoxW(NULL, L"Some files of Cosquad Typing are missing. Please install it again.", L"Cosquad Typing", MB_ICONERROR);
        return 1;
    }
    args[0] = given[0];
    args[1] = script;
    for (int i = 1; i < count; i++) args[i + 1] = given[i];
    return run(count + 1, args);
}
