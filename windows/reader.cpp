// Read the signed-in desktop's public UI Automation providers only.
#include "channel.h"
#include <objbase.h>
#include <dwmapi.h>
#include <oleauto.h>
#include <uiautomation.h>
#include <wrl/client.h>
#include <chrono>
#include <algorithm>
#include <thread>
#include <mutex>
#include <atomic>
#include <unordered_set>
using namespace Microsoft::WRL;
using std::string;
using std::to_string;
using Clock = std::chrono::steady_clock;
using Element = IUIAutomationElement;
using Request = IUIAutomationCacheRequest;

static HANDLE output, focusWake, treeWake;
static std::mutex writer;
static std::atomic<unsigned> desktopEpoch{0};
static std::atomic<bool> locked{true}, connected{false};
static DWORD login;
constexpr int maxChars=65536, maxNodes=5000;
constexpr size_t maxBody=6*1024*1024;

static string elapsed(Clock::time_point start) {
    auto us=std::chrono::duration_cast<std::chrono::microseconds>(Clock::now()-start).count();
    return to_string(us/1000) + "." + to_string(1000+us%1000).substr(1);
}
static bool normalDesktop() {
    if (WTSGetActiveConsoleSessionId()!=login) return false;
    HDESK d=OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS);
    if (!d) return false;
    wchar_t name[256];
    DWORD bytes=0;
    bool ok=GetUserObjectInformationW(d, UOI_NAME, name, sizeof(name), &bytes);
    CloseDesktop(d);
    return ok && !_wcsicmp(name,L"Default");
}
static bool send(const string &line, unsigned epoch, bool force=false) {
    std::lock_guard<std::mutex> guard(writer);
    if (!force && (locked || epoch!=desktopEpoch || !normalDesktop())) return false;
    if (!connected) return false;
    if (!writeAll(output,line.data(),line.size()) || !writeAll(output,"\n",1)) {
        connected=false;
        locked=true;
        ++desktopEpoch;
        return false;
    }
    return true;
}
static string quote(const string &s) {
    string out="\"";
    for (unsigned char c:s) {
        if (c=='"' || c=='\\') out+='\\';
        if (c<32) {
            const char *h="0123456789abcdef";
            out+="\\u00"; out+=h[c>>4];out+=h[c&15];
        } else out+=c;
    }
    out+='"';
    return out;
}
static string utf8(BSTR b, bool &cut) {
    if (!b) return {};
    int count=SysStringLen(b);
    if (count>maxChars) { count=maxChars; cut=true; }
    int size=WideCharToMultiByte(CP_UTF8,0,b,count,nullptr,0,nullptr,nullptr);
    string s(size,0);
    if (size) WideCharToMultiByte(CP_UTF8,0,b,count,s.data(),size,nullptr,nullptr);
    return s;
}
struct Property {
    VARIANT v{};
    Property(Element *e, PROPERTYID key) { e->GetCachedPropertyValueEx(key,TRUE,&v); }
    ~Property() { VariantClear(&v); }
    string text(bool &cut) { return v.vt==VT_BSTR ? utf8(v.bstrVal,cut) : ""; }
    bool yes() { return v.vt==VT_BOOL && v.boolVal; }
    int number(int def=-1) { return v.vt==VT_I4 ? (int)v.lVal : def; }
};
static const char* role(int id) {
    // UIA_ButtonControlTypeId through UIA_AppBarControlTypeId are contiguous.
    const char *roles[]={"button","calendar","check box","combo box","edit","link",
        "image","list item","list","menu","menu bar","menu item","progress bar",
        "radio button","scroll bar","slider","spinner","status bar","tab","tab item",
        "text","toolbar","tooltip","tree","tree item","custom","group","thumb","grid",
        "data item","document","split button","window","pane","header","header item",
        "table","title bar","separator","semantic zoom","app bar"};
    unsigned n=id-UIA_ButtonControlTypeId;
    return n<sizeof(roles)/sizeof(roles[0]) ? roles[n] : "control";
}
static ComPtr<IUIAutomation> automation() {
    ComPtr<IUIAutomation> ui;
    if (FAILED(CoCreateInstance(__uuidof(CUIAutomation8),nullptr,CLSCTX_INPROC_SERVER,
                                IID_PPV_ARGS(&ui)))) ExitProcess(13);
    ComPtr<IUIAutomation2> u2;
    if (SUCCEEDED(ui.As(&u2))) { u2->put_ConnectionTimeout(1500); u2->put_TransactionTimeout(900); }
    return ui;
}
static ComPtr<Request> request(IUIAutomation *ui, bool bulk) {
    ComPtr<Request> req;
    ComPtr<IUIAutomationCondition> raw;
    HRESULT hr=ui->CreateCacheRequest(&req);
    if (FAILED(hr)) ExitProcess(hr);
    VARIANT visible{};
    visible.vt=VT_BOOL;
    visible.boolVal=VARIANT_FALSE;
    hr=bulk ? ui->CreatePropertyCondition(UIA_IsOffscreenPropertyId,visible,&raw) :
              ui->CreateTrueCondition(&raw);
    if (FAILED(hr)) ExitProcess(17);
    req->put_TreeScope(bulk ? TreeScope_Subtree : TreeScope_Element);
    req->put_TreeFilter(raw.Get());
    for (PROPERTYID id:{UIA_NativeWindowHandlePropertyId,UIA_HeadingLevelPropertyId,UIA_RuntimeIdPropertyId,UIA_ProcessIdPropertyId,UIA_ControlTypePropertyId,
        UIA_NamePropertyId,UIA_BoundingRectanglePropertyId,UIA_IsPasswordPropertyId,
        UIA_HasKeyboardFocusPropertyId,UIA_IsOffscreenPropertyId,UIA_IsEnabledPropertyId,
        UIA_ValueValuePropertyId,UIA_ValueIsReadOnlyPropertyId,UIA_ToggleToggleStatePropertyId,
        UIA_SelectionItemIsSelectedPropertyId,UIA_ExpandCollapseExpandCollapseStatePropertyId,
        UIA_RangeValueValuePropertyId,UIA_HelpTextPropertyId,
        UIA_IsTextPatternAvailablePropertyId}) req->AddProperty(id);
    return req;
}
static string runtimeId(Element *e) {
    Property id(e,UIA_RuntimeIdPropertyId);
    string key;
    if (id.v.vt == (VT_I4|VT_ARRAY) && id.v.parray && SafeArrayGetDim(id.v.parray)==1) {
        LONG low=0,high=-1;
        SafeArrayGetLBound(id.v.parray,1,&low);
        SafeArrayGetUBound(id.v.parray,1,&high);
        for (LONG i=low; i<=high && i<low+64; ++i) {
            LONG value;
            if (SUCCEEDED(SafeArrayGetElement(id.v.parray,&i,&value)))
                key+="."+to_string(value);
        }
    }
    return key.empty() ? "" : "u"+to_string(Property(e,UIA_ProcessIdPropertyId).number(0))+key;
}
// TextPattern supplies only visible ranges. For native editors, keep line
// rectangles so reading the third visible line starts on that line.
static void visibleText(Element *e, string &out, string &lines, bool &cut) {
    ComPtr<IUIAutomationTextPattern> text;
    ComPtr<IUIAutomationTextRangeArray> ranges;
    if (FAILED(e->GetCurrentPatternAs(UIA_TextPatternId,IID_PPV_ARGS(&text))) || !text ||
        FAILED(text->GetVisibleRanges(&ranges)) || !ranges) return;
    int n=0, offset=0;
    ranges->get_Length(&n);
    for (int i=0; i<n && i<160 && offset<maxChars; ++i) {
        ComPtr<IUIAutomationTextRange> range;
        if (FAILED(ranges->GetElement(i,&range)) || !range) continue;
        BSTR b=nullptr;
        if (FAILED(range->GetText(maxChars-offset,&b))) continue;
        string part=utf8(b,cut);
        SysFreeString(b);
        while (!part.empty() && (part.back()=='\n' || part.back()=='\r')) part.pop_back();
        if (part.empty()) continue;
        int end=offset+std::count_if(part.begin(),part.end(),[](unsigned char c){return (c&0xc0)!=0x80;});
        SAFEARRAY *boxes=nullptr;
        if (SUCCEEDED(range->GetBoundingRectangles(&boxes)) && boxes) {
            double *r=nullptr;
            if (SafeArrayGetDim(boxes)==1 && boxes->rgsabound[0].cElements==4 &&
                SUCCEEDED(SafeArrayAccessData(boxes,(void**)&r))) {
                if (r[2]>=1 && r[3]>=1) {
                    if (!lines.empty()) lines+=",";
                    lines+="["+to_string(offset)+","+to_string(end);
                    for (int j=0; j<4; ++j) lines+=","+to_string((int)r[j]);
                    lines+="]";
                }
                SafeArrayUnaccessData(boxes);
            }
            SafeArrayDestroy(boxes);
        }
        out+=part+"\n";
        offset=end+1;
    }
    if (!out.empty()) out.pop_back();
    if (n>160 || offset>=maxChars) cut=true;
}
// A browser often reports one bounding box spanning the end of one line
// and the start of the next. Ask the document for this child's real runs.
static string wrapped(IUIAutomationTextPattern *doc, Element *e, const string &name) {
    ComPtr<IUIAutomationTextRange> range;
    if (FAILED(doc->RangeFromChild(e,&range)) || !range) return {};
    SAFEARRAY *boxes=nullptr;
    if (FAILED(range->GetBoundingRectangles(&boxes)) || !boxes) return {};
    std::vector<double> rect;
    double *ptr=nullptr;
    if (SafeArrayGetDim(boxes)==1 && boxes->rgsabound[0].cElements<=640 &&
        SUCCEEDED(SafeArrayAccessData(boxes,(void**)&ptr))) {
        rect.assign(ptr,ptr+boxes->rgsabound[0].cElements);
        SafeArrayUnaccessData(boxes);
    }
    SafeArrayDestroy(boxes);
    if (rect.size()<=4 || rect.size()%4) return {};
    string lines, check;
    int offset=0;
    for (size_t i=0; i<rect.size(); i+=4) {
        if (rect[i+2]<1 || rect[i+3]<1) return {};
        ComPtr<IUIAutomationTextRange> row;
        if (FAILED(range->Clone(&row)) || !row) return {};
        constexpr auto start=TextPatternRangeEndpoint_Start, end=TextPatternRangeEndpoint_End;
        if (i+4<rect.size()) {
            int moved=0, diff=0;
            if (FAILED(row->MoveEndpointByRange(end,range.Get(),start)) ||
                FAILED(row->MoveEndpointByUnit(end,TextUnit_Line,1,&moved)) || moved!=1 ||
                FAILED(row->CompareEndpoints(end,range.Get(),end,&diff)) || diff>=0 ||
                FAILED(range->MoveEndpointByRange(start,row.Get(),end))) return {};
        }
        BSTR b=nullptr;
        if (FAILED(row->GetText(maxChars,&b))) return {};
        bool cut=false;
        string part=utf8(b,cut);
        SysFreeString(b);
        if (cut || part.empty()) return {};
        check+=part;
        int stop=offset+std::count_if(part.begin(),part.end(),[](unsigned char c){return (c&0xc0)!=0x80;});
        if (!lines.empty()) lines+=",";
        lines+="["+to_string(offset)+","+to_string(stop);
        for (int j=0;j<4;++j) lines+=","+to_string((int)rect[i+j]);
        lines+="]";
        offset=stop;
    }
    return check==name?lines:"";
}

// Native windows, front to back. Leave a plane even without a UIA provider
// so a blank foreground window never reads the button behind it.
struct Desktop {
    string layers;
    std::vector<HWND> handles;
    HRGN free;
    Desktop() {
        free=CreateRectRgn(0,0,GetSystemMetrics(SM_CXSCREEN),GetSystemMetrics(SM_CYSCREEN));
        EnumWindows(add, reinterpret_cast<LPARAM>(this));
        DeleteObject(free);
    }
    static BOOL CALLBACK add(HWND hwnd, LPARAM param) {
        auto &self=*reinterpret_cast<Desktop*>(param);
        RECT r{};
        DWORD cloaked=0;
        if (!IsWindowVisible(hwnd) || IsIconic(hwnd) ||
            (SUCCEEDED(DwmGetWindowAttribute(hwnd,DWMWA_CLOAKED,&cloaked,sizeof(cloaked))) && cloaked))
            return TRUE;
        if (FAILED(DwmGetWindowAttribute(hwnd,DWMWA_EXTENDED_FRAME_BOUNDS,&r,sizeof(r))) &&
            !GetWindowRect(hwnd,&r)) return TRUE;
        if (r.right<=r.left || r.bottom<=r.top || r.right<=0 || r.bottom<=0 ||
            r.left>=GetSystemMetrics(SM_CXSCREEN) || r.top>=GetSystemMetrics(SM_CYSCREEN)) return TRUE;
        if (GetWindowLongPtrW(hwnd,GWL_EXSTYLE)&WS_EX_LAYERED) {
            BYTE opacity=255;
            DWORD flags=0;
            if (GetLayeredWindowAttributes(hwnd,nullptr,&opacity,&flags) &&
                (flags&LWA_ALPHA) && !opacity) return TRUE;
        }
        if (!RectInRegion(self.free,&r)) return TRUE;
        HRGN top=CreateRectRgnIndirect(&r);
        CombineRgn(self.free,self.free,top,RGN_DIFF);
        DeleteObject(top);
        self.handles.push_back(hwnd);
        if (!self.layers.empty()) self.layers+=",";
        self.layers+="{\"id\":\""+to_string((uintptr_t)hwnd)+"\",\"bounds\":["+
            to_string(r.left)+","+to_string(r.top)+","+to_string(r.right-r.left)+","+
            to_string(r.bottom-r.top)+"]}";
        return TRUE;
    }
};
struct Frame {
    int count=0, gaps=0, documents=0;
    bool limited=false;
    string nodes, window, focus="null";
    const Desktop *layers=nullptr;
    std::unordered_set<string> identifiers;
    Clock::time_point start=Clock::now();
    string node(Element *e, const string& parent, const string& id, bool leaf, IUIAutomationTextPattern *doc) {
        bool cut=false;
        int type=Property(e,UIA_ControlTypePropertyId).number();
        bool focused=Property(e,UIA_HasKeyboardFocusPropertyId).yes();
        string name=Property(e,UIA_NamePropertyId).text(cut);
        string value;
        string help=Property(e,UIA_HelpTextPropertyId).text(cut);
        string text, lines;
        if (focused) focus=quote(id);
        {
            bool editor=(leaf && type==UIA_DocumentControlTypeId) || type==UIA_EditControlTypeId;
            if (editor && Property(e,UIA_IsTextPatternAvailablePropertyId).yes()) {
                if (documents++ < 24) visibleText(e,text,lines,cut);
                else cut=true;
            } else if (type!=UIA_DocumentControlTypeId && type!=UIA_HyperlinkControlTypeId)
                value=Property(e,UIA_ValueValuePropertyId).text(cut);
            Property range(e,UIA_RangeValueValuePropertyId);
            if (range.v.vt==VT_R8 && value.empty()) value=to_string(range.v.dblVal);
        }
        RECT r{};
        e->get_CachedBoundingRectangle(&r);
        if (doc && (type==UIA_TextControlTypeId || type==UIA_HyperlinkControlTypeId) &&
            name.size()>5 && r.bottom-r.top>24 && r.top<GetSystemMetrics(SM_CYSCREEN) && r.bottom>0) {
            lines=wrapped(doc,e,name);
            if (!lines.empty()) text=name;
        }
        int heading=Property(e,UIA_HeadingLevelPropertyId).number()-80050;
        string out="{\"id\":"+quote(id)+",\"parent\":"+(parent.empty()?"null":quote(parent))+
             ",\"role\":"+quote(heading>=1 && heading<=9?"heading":role(type))+",\"name\":"+quote(name);
        if (heading>=1 && heading<=9) out+=",\"level\":"+to_string(heading);
        out+=",\"window\":"+quote(window);
        if (!lines.empty()) out+=",\"lines\":["+lines+"]";
        if (!value.empty()) out+=",\"value\":"+quote(value);
        if (!text.empty() && text!=value) out+=",\"text\":"+quote(text);
        if (!help.empty() && help!=name) out+=",\"description\":"+quote(help);
        if (r.right>r.left && r.bottom>r.top
            && r.left>-100000 && r.top>-100000 && r.right<100000 && r.bottom<100000)
            out+=",\"bounds\":["+to_string(r.left)+","+to_string(r.top)+","+
                 to_string(r.right-r.left)+","+to_string(r.bottom-r.top)+"]";
        if (!Property(e,UIA_IsEnabledPropertyId).yes()) out+=",\"disabled\":true";
        if (focused) out+=",\"focused\":true";
        if (Property(e,UIA_IsOffscreenPropertyId).yes()) out+=",\"offscreen\":true";
        if (Property(e,UIA_ValueIsReadOnlyPropertyId).yes()) out+=",\"readonly\":true";
        if (Property(e,UIA_SelectionItemIsSelectedPropertyId).yes()) out+=",\"selected\":true";
        int state=Property(e,UIA_ToggleToggleStatePropertyId).number();
        if (state>=0 && state<3) out+=string(",\"checked\":")+(state==2?"\"mixed\"":state?"true":"false");
        int expand=Property(e,UIA_ExpandCollapseExpandCollapseStatePropertyId).number();
        if (expand>=0 && expand<3) out+=string(",\"expanded\":")+(expand?"true":"false");
        if (cut) { out+=",\"truncated\":true"; limited=true; }
        return out+"}";
    }
    bool walk(Element *e, const string &parent, int depth, IUIAutomationTextPattern *doc=nullptr) {
        if (count>=maxNodes || nodes.size()>=maxBody || Clock::now()-start>std::chrono::seconds(2)) {
            limited=true; return false;
        }
        if (Property(e,UIA_IsPasswordPropertyId).yes()) return true;
        // An owned dialog can also appear inside its owner's UIA subtree.
        UIA_HWND native=nullptr;
        if (depth && SUCCEEDED(e->get_CachedNativeWindowHandle(&native)) && native &&
            to_string((uintptr_t)native)!=window && std::find(layers->handles.begin(),
            layers->handles.end(),(HWND)native)!=layers->handles.end()) return true;
        string key=runtimeId(e);
        if (key.empty()) key="index-"+to_string(count);
        if (!identifiers.insert(key).second) { ++gaps; return true; }
        ComPtr<IUIAutomationElementArray> children;
        if (FAILED(e->GetCachedChildren(&children))) ++gaps;
        int size=0;
        if (children) children->get_Length(&size);
        if (count++) nodes+=",";
        nodes+=node(e,parent,key,size==0,doc);
        ComPtr<IUIAutomationTextPattern> inner;
        if (size && Property(e,UIA_ControlTypePropertyId).number()==UIA_DocumentControlTypeId &&
            SUCCEEDED(e->GetCurrentPatternAs(UIA_TextPatternId,IID_PPV_ARGS(&inner))) && inner) doc=inner.Get();
        if (depth>=64 && size) { limited=true; return true; }
        for (int i=0; i<size; ++i) {
            ComPtr<Element> child;
            if (FAILED(children->GetElement(i,&child)) || !child) { ++gaps; continue; }
            if (!walk(child.Get(),key,depth+1,doc)) return false;
        }
        return true;
    }
};
static string dimensions() {
    return ",\"width\":"+to_string(GetSystemMetrics(SM_CXSCREEN))+
           ",\"height\":"+to_string(GetSystemMetrics(SM_CYSCREEN));
}

static void treeLoop() {
    CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    auto ui=automation(); auto req=request(ui.Get(),true);
    for (;;) {
        WaitForSingleObject(treeWake,1400);
        if (locked) continue;
        unsigned epoch=desktopEpoch;
        Frame f;
        Desktop layer;
        f.layers=&layer;
        // A native top-level window may be a nested UIA dialog or popup.
        // Query it directly so its labels stay on the right clipping plane.
        for (HWND handle:layer.handles) {
            if (epoch!=desktopEpoch) break;
            ComPtr<Element> cached;
            if (FAILED(ui->ElementFromHandleBuildCache(handle,req.Get(),&cached)) || !cached) {
                ++f.gaps;
                continue;
            }
            f.window=to_string((uintptr_t)handle);
            if (!f.walk(cached.Get(),"",0)) break;
        }
        if (layer.layers!=Desktop().layers || epoch!=desktopEpoch) {
            SetEvent(treeWake);
            Sleep(16);
            continue;
        }
        send("{\"type\":\"tree\",\"ms\":"+elapsed(f.start)+dimensions()+
             ",\"windows\":["+layer.layers+"],\"focus\":"+f.focus+
             ",\"gaps\":"+to_string(f.gaps)+",\"limited\":"+(f.limited?"true":"false")+
             ",\"nodes\":["+f.nodes+"]}",epoch);
        Sleep(32); // Coalesce UIA property notifications.
    }
}
static void focusLoop() {
    HRESULT init=CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    if (FAILED(init)) ExitProcess(108);
    auto ui=automation(); auto req=request(ui.Get(),false);
    string last;
    unsigned previous=0;
    for (;;) {
        WaitForSingleObject(focusWake,330);
        if (locked) continue;
        unsigned epoch=desktopEpoch;
        Frame f;
        ComPtr<Element> e;
        string content="null";
        if (SUCCEEDED(ui->GetFocusedElementBuildCache(req.Get(),&e)) && e) {
            string id=runtimeId(e.Get());
            if (!id.empty() && !Property(e.Get(),UIA_IsPasswordPropertyId).yes()) content=quote(id);
        }
        content=",\"id\":"+content;
        if (last!=content || previous!=epoch) {
            if (send("{\"type\":\"focus\",\"ms\":"+elapsed(f.start)+content+"}",epoch)) {
                last=std::move(content); previous=epoch;
                SetEvent(treeWake);
            }
        }
        Sleep(6);
    }
}

// UIA notifications run on COM's thread pool. Never block the provider or
// marshal elements into the tree traversal. Re-read focus on our own worker.
class Events final : public IUIAutomationFocusChangedEventHandler,
                     public IUIAutomationEventHandler,
                     public IUIAutomationStructureChangedEventHandler,
                     public IUIAutomationPropertyChangedEventHandler {
    std::atomic<ULONG> refs{1};
public:
    ULONG STDMETHODCALLTYPE AddRef() override { return ++refs; }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n=--refs; if (!n) delete this; return n;
    }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id, void **p) override {
        if (!p) return E_POINTER;
        *p=nullptr;
        if (id==__uuidof(IUnknown) || id==__uuidof(IUIAutomationFocusChangedEventHandler))
            *p=static_cast<IUIAutomationFocusChangedEventHandler*>(this);
        else if (id==__uuidof(IUIAutomationEventHandler))
            *p=static_cast<IUIAutomationEventHandler*>(this);
        else if (id==__uuidof(IUIAutomationStructureChangedEventHandler))
            *p=static_cast<IUIAutomationStructureChangedEventHandler*>(this);
        else if (id==__uuidof(IUIAutomationPropertyChangedEventHandler))
            *p=static_cast<IUIAutomationPropertyChangedEventHandler*>(this);
        else return E_NOINTERFACE;
        AddRef(); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE HandleFocusChangedEvent(Element*) override {
        SetEvent(focusWake); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE HandleStructureChangedEvent(Element*, StructureChangeType, SAFEARRAY*) override {
        SetEvent(treeWake); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE HandleAutomationEvent(Element*,EVENTID) override {
        SetEvent(focusWake); SetEvent(treeWake); return S_OK;
    }
    HRESULT STDMETHODCALLTYPE HandlePropertyChangedEvent(Element*,PROPERTYID,VARIANT) override {
        SetEvent(focusWake); SetEvent(treeWake); return S_OK;
    }
};
static void eventsLoop() {
    CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    auto ui=automation();
    ComPtr<Element> desktop;
    if (FAILED(ui->GetRootElement(&desktop)) || !desktop) return;
    auto *events=new Events;
    ui->AddFocusChangedEventHandler(nullptr,events);
    ui->AddAutomationEventHandler(UIA_Text_TextChangedEventId,desktop.Get(),TreeScope_Subtree,nullptr,events);
    ui->AddAutomationEventHandler(UIA_LayoutInvalidatedEventId,desktop.Get(),TreeScope_Subtree,nullptr,events);
    PROPERTYID props[]={UIA_ScrollVerticalScrollPercentPropertyId,UIA_ScrollHorizontalScrollPercentPropertyId,
                        UIA_ValueValuePropertyId,UIA_NamePropertyId,UIA_ToggleToggleStatePropertyId,
                        UIA_SelectionItemIsSelectedPropertyId,UIA_IsPasswordPropertyId,UIA_BoundingRectanglePropertyId,
                        UIA_IsOffscreenPropertyId};
    ui->AddPropertyChangedEventHandlerNativeArray(desktop.Get(),TreeScope_Subtree,nullptr,events,
                                                 props,sizeof(props)/sizeof(props[0]));
    ui->AddStructureChangedEventHandler(desktop.Get(),TreeScope_Subtree,nullptr,events);
    events->Release();
    Sleep(INFINITE);
}
int WINAPI wWinMain(HINSTANCE,HINSTANCE,PWSTR,int) {
    CoInitializeEx(nullptr,COINIT_MULTITHREADED);
    SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    if (!ProcessIdToSessionId(GetCurrentProcessId(),&login) || !login ||
        WTSGetActiveConsoleSessionId()!=login) return 1;
    output=makeServer();
    if (output==INVALID_HANDLE_VALUE) return 2;
    acceptRelay(output);
    focusWake=CreateEventW(nullptr,FALSE,TRUE,nullptr);
    treeWake=CreateEventW(nullptr,FALSE,TRUE,nullptr);
    connected=true;
    locked=!normalDesktop();
    if (locked) send("{\"type\":\"locked\"}",0,true);
    // Initialize the UIA core before starting independent MTA workers.
    // Parallel cold activation can fail in CreateCacheRequest on Windows 11.
    auto warm=automation();
    auto firstRequest=request(warm.Get(),false);
    std::thread(focusLoop).detach();
    std::thread(eventsLoop).detach();
    std::thread(treeLoop).detach();
    DWORD last=0;
    bool settling=false;
    for (unsigned tick=0;;tick++) {
        bool joining=!connected;
        if (joining) {
            DisconnectNamedPipe(output);
            acceptRelay(output);
            connected=true;
        }
        bool blocked=!normalDesktop();
        if (joining || locked!=blocked) {
            locked=blocked;
            ++desktopEpoch;
            if (blocked) send("{\"type\":\"locked\"}",desktopEpoch,true);
            else { SetEvent(focusWake); SetEvent(treeWake); }
        }
        // Browsers can scroll without a UIA event. Only the timestamp of
        // the last desktop input is needed, never the key or coordinates.
        LASTINPUTINFO activity{sizeof(LASTINPUTINFO),0};
        if (!locked && GetLastInputInfo(&activity)) {
            if (activity.dwTime!=last) {
                last=activity.dwTime;
                settling=true;
                SetEvent(treeWake);
            } else if (settling && GetTickCount()-last>=225) {
                settling=false;
                SetEvent(treeWake);
            }
        }
        if (tick%40==0) send("{\"type\":\"ping\"}",desktopEpoch,true);
        Sleep(25);
    }
}
