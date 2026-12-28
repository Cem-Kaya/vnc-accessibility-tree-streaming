#include "channel.h"

// Run from OpenSSH. Relay bytes from the interactive helper to the SSH pipe.
int main() {
    HANDLE output = GetStdHandle(STD_OUTPUT_HANDLE);
    if (GetFileType(output) != FILE_TYPE_PIPE) return 1;
    HANDLE pipe = CreateFileW(channel, GENERIC_READ, 0, nullptr, OPEN_EXISTING,
                              SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, nullptr);
    ULONG pid;
    DWORD session = WTSGetActiveConsoleSessionId();
    if (pipe == INVALID_HANDLE_VALUE || session == 0 || session == 0xffffffff ||
        !GetNamedPipeServerProcessId(pipe, &pid) || !isPeer(pid, L"reader.exe", session)) return 2;
    char data[64*1024];
    DWORD got;
    while (ReadFile(pipe, data, sizeof(data), &got, nullptr) && got)
        if (!writeAll(output, data, got)) break;
    CloseHandle(pipe);
    return 0;
}
