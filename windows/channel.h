// Private, single-reader byte stream between the interactive desktop and an SSH session.
#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <sddl.h>
#include <string>
#include <vector>

constexpr auto channel = L"\\\\.\\pipe\\AccessibilityTree.v1";

// Both endpoints live next to one another. Do not talk to another process that
// just happens to have taken the pipe name.
inline bool isPeer(DWORD pid, const wchar_t *expectedName, DWORD session) {
    DWORD sid;
    if (!ProcessIdToSessionId(pid, &sid) || sid != session) return false;
    HANDLE other = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (!other) return false;
    wchar_t otherPath[32768], ownPath[32768];
    DWORD length = 32768;
    bool ok = QueryFullProcessImageNameW(other, 0, otherPath, &length);
    CloseHandle(other);
    if (!ok || !GetModuleFileNameW(nullptr, ownPath, 32768)) return false;
    std::wstring expected(ownPath);
    expected.resize(expected.find_last_of(L"\\") + 1);
    expected += expectedName;
    return !_wcsicmp(otherPath, expected.c_str());
}

inline bool writeAll(HANDLE stream, const char *data, size_t bytes) {
    while (bytes) {
        DWORD n = 0;
        if (!WriteFile(stream, data, (DWORD)bytes, &n, nullptr) || !n) return false;
        data += n;
        bytes -= n;
    }
    return true;
}

inline HANDLE makeServer() {
    HANDLE token;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token))
        return INVALID_HANDLE_VALUE;
    std::vector<BYTE> data(sizeof(TOKEN_USER) + SECURITY_MAX_SID_SIZE);
    DWORD size;
    bool ok = GetTokenInformation(token, TokenUser, data.data(), (DWORD)data.size(), &size);
    CloseHandle(token);
    LPWSTR sid = nullptr;
    if (!ok || !ConvertSidToStringSidW(((TOKEN_USER*)data.data())->User.Sid, &sid))
        return INVALID_HANDLE_VALUE;
    std::wstring dacl = std::wstring(L"D:P(A;;GA;;;") + sid + L")";
    LocalFree(sid);
    PSECURITY_DESCRIPTOR sd;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(dacl.c_str(), SDDL_REVISION_1,
                                                              &sd, nullptr))
        return INVALID_HANDLE_VALUE;
    SECURITY_ATTRIBUTES sa { sizeof(sa), sd, FALSE };
    HANDLE stream = CreateNamedPipeW(channel, PIPE_ACCESS_OUTBOUND | FILE_FLAG_FIRST_PIPE_INSTANCE,
        PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
        1, 256*1024, 0, 0, &sa);
    LocalFree(sd);
    return stream;
}

// Keep the single pipe for this sign-in. A dropped client can reconnect.
inline void acceptRelay(HANDLE pipe) {
    for (;;) {
        ULONG session;
        if ((ConnectNamedPipe(pipe,nullptr) || GetLastError()==ERROR_PIPE_CONNECTED) &&
            GetNamedPipeClientSessionId(pipe,&session) && session==0) return;
        DisconnectNamedPipe(pipe);
        Sleep(50);
    }
}
