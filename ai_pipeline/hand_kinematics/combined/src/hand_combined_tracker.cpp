#ifndef HAND_INDEX_TRACKER_BUILD
#define HAND_INDEX_TRACKER_BUILD
#endif
#include "hand_index_tracker.h"
#include "hand_combined.h"
#include "gesture_forest_internal.h"

#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <cmath>
#include <cstddef>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <limits>
#include <mutex>
#include <new>
#include <string>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

#ifndef HAND_INDEX_PYTHON_BASE
#define HAND_INDEX_PYTHON_BASE ""   // baked in by CMake: sys.base_prefix of the build interpreter
#endif

namespace {

constexpr const char* kVersion = "1.0.0";

std::mutex g_runtime_mutex;

struct GilGuard {
    GilGuard() : state(PyGILState_Ensure()) {}
    ~GilGuard() { PyGILState_Release(state); }

    GilGuard(const GilGuard&) = delete;
    GilGuard& operator=(const GilGuard&) = delete;

    PyGILState_STATE state;
};

struct PyRef {
    explicit PyRef(PyObject* object = nullptr) : object(object) {}
    ~PyRef() { Py_XDECREF(object); }

    PyRef(const PyRef&) = delete;
    PyRef& operator=(const PyRef&) = delete;

    PyRef(PyRef&& other) noexcept : object(other.release()) {}
    PyRef& operator=(PyRef&& other) noexcept {
        if (this != &other) {
            Py_XDECREF(object);
            object = other.release();
        }
        return *this;
    }

    PyObject* get() const { return object; }
    PyObject* release() {
        PyObject* result = object;
        object = nullptr;
        return result;
    }

    PyObject* object;
};

void write_error(char* buffer, size_t capacity, const std::string& message) {
    if (buffer == nullptr || capacity == 0) {
        return;
    }
    const size_t count = (message.size() < capacity - 1) ? message.size() : capacity - 1;
    if (count > 0) {
        std::memcpy(buffer, message.data(), count);
    }
    buffer[count] = '\0';
}

void mark_lost(hand_index_result* result) {
    result->valid = 0;
    result->status = HAND_INDEX_STATUS_LOST;
    result->landmark_index = HAND_INDEX_LANDMARK_INDEX;
    result->x = -1.0f;
    result->y = -1.0f;
    result->camera_x = -1.0f;
    result->camera_y = -1.0f;
}

std::string describe_exception_value(PyObject* type, PyObject* value) {
    std::string message;
    if (type != nullptr) {
        PyRef type_name(PyObject_GetAttrString(type, "__name__"));
        const char* type_text = nullptr;
        if (type_name.get() != nullptr) {
            type_text = PyUnicode_AsUTF8(type_name.get());
        }
        if (type_text != nullptr) {
            message = type_text;
        }
    }
    if (message.empty()) {
        message = "PythonError";
    }
    if (value != nullptr) {
        PyRef value_text(PyObject_Str(value));
        const char* text = nullptr;
        if (value_text.get() != nullptr) {
            text = PyUnicode_AsUTF8(value_text.get());
        }
        if (text != nullptr && text[0] != '\0') {
            message += ": ";
            message += text;
        }
    }
    PyErr_Clear();
    return message;
}

// Consumes the pending Python exception. The message contains the whole
// __cause__ / __context__ chain, because numpy (and others) re-raise a generic
// ImportError "from" the real failure (e.g. "DLL load failed ...").
std::string consume_python_exception(bool* is_model_error) {
    PyObject* type = nullptr;
    PyObject* value = nullptr;
    PyObject* traceback = nullptr;
    PyErr_Fetch(&type, &value, &traceback);

    if (is_model_error != nullptr) {
        *is_model_error = (type != nullptr) &&
            (PyErr_GivenExceptionMatches(type, PyExc_FileNotFoundError) != 0);
    }

    PyErr_NormalizeException(&type, &value, &traceback);
    PyRef type_ref(type);
    PyRef value_ref(value);
    PyRef traceback_ref(traceback);

    std::string message = describe_exception_value(type_ref.get(), value_ref.get());

    PyObject* current = value_ref.get();
    for (int depth = 0; current != nullptr && depth < 6; ++depth) {
        PyObject* next = PyException_GetCause(current);          // new reference
        if (next == nullptr) {
            next = PyException_GetContext(current);              // new reference
        }
        if (next == nullptr) {
            break;
        }
        PyRef next_ref(next);
        PyRef next_type(PyObject_Type(next));
        message += " | caused by ";
        message += describe_exception_value(next_type.get(), next);
        current = next;
        // next_ref may be released here; `current` stays valid because the
        // chain is owned by the exception that references it.
    }

    PyErr_Clear();
    return message;
}

// ---------------------------------------------------------------------------
// Deterministic interpreter start-up.
//
// Py_InitializeEx(0) with no configuration lets CPython guess its home from the
// host exe location, PATH, the registry, PYTHONHOME/PYTHONPATH, the user site
// directory and the global site-packages. That is how a "clean .venv" can still
// lose to some other numpy on the machine. When the caller supplies
// site_packages_dir we instead start an ISOLATED interpreter whose module search
// path is exactly:
//
//     python_dir, <base>\python3XX.zip, <base>\Lib, <base>\DLLs, site_packages_dir
//
// (<base> = the Python install the venv was created from; a venv has no stdlib
// of its own). Environment variables, user site and global site-packages are
// ignored. If site_packages_dir is NULL the old behaviour is kept.
// ---------------------------------------------------------------------------

bool g_strict_paths = false;   // true when this DLL created the interpreter in isolated mode

std::wstring utf8_to_wide(const std::string& text) {
#ifdef _WIN32
    if (text.empty()) {
        return std::wstring();
    }
    const int count = MultiByteToWideChar(
        CP_UTF8, 0, text.data(), static_cast<int>(text.size()), nullptr, 0);
    if (count <= 0) {
        return std::wstring();
    }
    std::wstring wide(static_cast<size_t>(count), L'\0');
    MultiByteToWideChar(
        CP_UTF8, 0, text.data(), static_cast<int>(text.size()), &wide[0], count);
    return wide;
#else
    return std::wstring(text.begin(), text.end());
#endif
}

std::string trim_copy(const std::string& value) {
    const char* whitespace = " \t\r\n\"";
    const size_t first = value.find_first_not_of(whitespace);
    if (first == std::string::npos) {
        return std::string();
    }
    const size_t last = value.find_last_not_of(whitespace);
    return value.substr(first, last - first + 1);
}

std::string strip_trailing_separators(std::string path) {
    while (!path.empty() && (path.back() == '/' || path.back() == '\\')) {
        path.pop_back();
    }
    return path;
}

std::string parent_directory(const std::string& path) {
    const std::string clean = strip_trailing_separators(path);
    const size_t cut = clean.find_last_of("/\\");
    if (cut == std::string::npos) {
        return std::string();
    }
    return clean.substr(0, cut);
}

bool file_exists(const std::string& path) {
    std::ifstream stream(path.c_str(), std::ios::binary);
    return static_cast<bool>(stream);
}

// site_packages_dir = <venv>\Lib\site-packages -> returns <venv> when it holds pyvenv.cfg.
std::string find_venv_root(const std::string& site_packages_dir) {
    std::string candidate = strip_trailing_separators(site_packages_dir);
    for (int level = 0; level < 3; ++level) {
        candidate = parent_directory(candidate);
        if (candidate.empty()) {
            break;
        }
        if (file_exists(candidate + "/pyvenv.cfg")) {
            return candidate;
        }
    }
    return std::string();
}

// pyvenv.cfg "home = <dir of the base python.exe>"
std::string read_pyvenv_home(const std::string& venv_root) {
    std::ifstream stream((venv_root + "/pyvenv.cfg").c_str());
    std::string line;
    while (std::getline(stream, line)) {
        const size_t equals = line.find('=');
        if (equals == std::string::npos) {
            continue;
        }
        if (trim_copy(line.substr(0, equals)) == "home") {
            return trim_copy(line.substr(equals + 1));
        }
    }
    return std::string();
}

// Base install that provides the standard library.
// Order: pyvenv.cfg of the venv -> HAND_INDEX_PYTHON_HOME env var -> path baked in at build time.
std::string resolve_python_home(const std::string& site_packages_dir, std::string& venv_root) {
    venv_root = find_venv_root(site_packages_dir);
    if (!venv_root.empty()) {
        const std::string home = read_pyvenv_home(venv_root);
        if (!home.empty()) {
            return home;
        }
    }
    const char* from_env = std::getenv("HAND_INDEX_PYTHON_HOME");
    if (from_env != nullptr && from_env[0] != '\0') {
        return from_env;
    }
    return HAND_INDEX_PYTHON_BASE;
}

bool append_search_path(PyConfig* config, const std::string& path, std::string& error) {
    const std::wstring wide = utf8_to_wide(path);
    const PyStatus status = PyWideStringList_Append(&config->module_search_paths, wide.c_str());
    if (PyStatus_Exception(status)) {
        error = std::string("Cannot extend module search path: ") +
            (status.err_msg != nullptr ? status.err_msg : "unknown error");
        return false;
    }
    return true;
}

bool init_isolated_python(const hand_index_config& config, std::string& error) {
    const std::string site_packages = strip_trailing_separators(config.site_packages_dir);

    std::string venv_root;
    const std::string home = strip_trailing_separators(resolve_python_home(site_packages, venv_root));
    if (home.empty()) {
        error = "Cannot locate the base Python install for site_packages_dir '" + site_packages +
            "' (no pyvenv.cfg with 'home =', HAND_INDEX_PYTHON_HOME unset, nothing baked in)";
        return false;
    }
    if (!file_exists(home + "/Lib/os.py")) {
        error = "Python home '" + home + "' has no Lib/os.py; the Python the venv was "
            "created from is missing. Recreate the .venv (setup.bat) and rebuild.";
        return false;
    }

    PyConfig py_config;
    PyConfig_InitIsolatedConfig(&py_config);   // ignores PYTHONHOME/PYTHONPATH/env, no argv parsing
    py_config.install_signal_handlers = 0;     // the host app owns signals
    py_config.site_import = 0;                 // no global/user site-packages; .pth handled below
    py_config.user_site_directory = 0;
    py_config.pathconfig_warnings = 0;

    PyStatus status = PyConfig_SetString(&py_config, &py_config.home, utf8_to_wide(home).c_str());
    if (!PyStatus_Exception(status) && !venv_root.empty()) {
        const std::string venv_python = venv_root + "/Scripts/python.exe";
        if (file_exists(venv_python)) {   // so sys.executable is the venv's python, not the host exe
            status = PyConfig_SetString(
                &py_config, &py_config.executable, utf8_to_wide(venv_python).c_str());
        }
    }

    bool ok = !PyStatus_Exception(status);
    if (ok) {
        py_config.module_search_paths_set = 1;
        const std::string zip_name = "/python" + std::to_string(PY_MAJOR_VERSION) +
            std::to_string(PY_MINOR_VERSION) + ".zip";
        ok = (config.python_dir == nullptr || config.python_dir[0] == '\0' ||
                 append_search_path(&py_config, config.python_dir, error)) &&
            append_search_path(&py_config, home + zip_name, error) &&
            append_search_path(&py_config, home + "/Lib", error) &&
            append_search_path(&py_config, home + "/DLLs", error) &&
            append_search_path(&py_config, site_packages, error);
        if (!ok) {
            PyConfig_Clear(&py_config);
            return false;
        }
        status = Py_InitializeFromConfig(&py_config);
    }
    PyConfig_Clear(&py_config);

    if (PyStatus_Exception(status)) {
        error = std::string("Py_InitializeFromConfig failed: ") +
            (status.err_msg != nullptr ? status.err_msg : "unknown error") +
            " (home='" + home + "')";
        return false;
    }
    g_strict_paths = true;
    return true;
}

bool ensure_python(const hand_index_config& config, std::string& error) {
    if (Py_IsInitialized()) {
        return true;   // host already owns an interpreter; we can only extend its sys.path
    }

    if (config.site_packages_dir != nullptr && config.site_packages_dir[0] != '\0') {
        if (!init_isolated_python(config, error)) {
            return false;
        }
    } else {
        Py_InitializeEx(0);
        if (!Py_IsInitialized()) {
            error = "Py_InitializeEx failed";
            return false;
        }
    }

    PyEval_SaveThread();
    return true;
}

// Prints where this interpreter is actually importing from. Called only on import failures.
void print_python_environment() {
    PyRun_SimpleString(
        "import sys\n"
        "print('[hand_index_tracker] executable=%r' % (sys.executable,), file=sys.stderr)\n"
        "print('[hand_index_tracker] prefix=%r base_prefix=%r' % (sys.prefix, sys.base_prefix), file=sys.stderr)\n"
        "print('[hand_index_tracker] sys.path=%r' % (sys.path,), file=sys.stderr)\n"
        "print('[hand_index_tracker] numpy modules=%r' % ([getattr(m, '__file__', None) "
        "for n, m in sys.modules.items() if n == 'numpy'],), file=sys.stderr)\n");
}

// In isolated mode site.py is not run at start-up; addsitedir() appends the dir
// (if missing) and processes .pth files, exactly like a normal start-up would.
bool process_site_dir(const char* path, std::string& error) {
    if (!g_strict_paths || path == nullptr || path[0] == '\0') {
        return true;
    }
    PyRef site_module(PyImport_ImportModule("site"));
    if (site_module.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    PyRef path_object(PyUnicode_DecodeFSDefault(path));
    if (path_object.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    PyRef result(PyObject_CallMethod(site_module.get(), "addsitedir", "O", path_object.get()));
    if (result.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    return true;
}

bool add_sys_path(const char* path, std::string& error) {
    if (path == nullptr || path[0] == '\0') {
        return true;
    }

    PyObject* sys_path = PySys_GetObject("path");
    if (sys_path == nullptr || !PyList_Check(sys_path)) {
        error = "Python sys.path is unavailable";
        return false;
    }

    PyRef path_object(PyUnicode_DecodeFSDefault(path));
    if (path_object.get() == nullptr) {
        bool ignored_model_error = false;
        error = consume_python_exception(&ignored_model_error);
        return false;
    }

    const int contains = PySequence_Contains(sys_path, path_object.get());
    if (contains < 0) {
        bool ignored_model_error = false;
        error = consume_python_exception(&ignored_model_error);
        return false;
    }
    if (contains == 0 && PyList_Insert(sys_path, 0, path_object.get()) < 0) {
        bool ignored_model_error = false;
        error = consume_python_exception(&ignored_model_error);
        return false;
    }
    return true;
}

bool set_float_kwarg(PyObject* kwargs, const char* name, double value, std::string& error) {
    PyRef object(PyFloat_FromDouble(value));
    if (object.get() == nullptr) {
        bool ignored_model_error = false;
        error = consume_python_exception(&ignored_model_error);
        return false;
    }
    if (PyDict_SetItemString(kwargs, name, object.get()) < 0) {
        bool ignored_model_error = false;
        error = consume_python_exception(&ignored_model_error);
        return false;
    }
    return true;
}

bool is_finite(float value) {
    return std::isfinite(static_cast<double>(value)) != 0;
}

bool validate_config(const hand_index_config& config, std::string& error) {
    if (config.abi_version != HAND_INDEX_ABI_VERSION) {
        error = "Unsupported hand_index_config ABI version";
        return false;
    }

    const float left = config.tracking_region[0];
    const float top = config.tracking_region[1];
    const float right = config.tracking_region[2];
    const float bottom = config.tracking_region[3];
    if (!is_finite(left) || !is_finite(top) || !is_finite(right) || !is_finite(bottom) ||
        !(0.0f <= left && left < right && right <= 1.0f) ||
        !(0.0f <= top && top < bottom && bottom <= 1.0f)) {
        error = "tracking_region must be (left, top, right, bottom) with 0 <= left < right <= 1 and 0 <= top < bottom <= 1";
        return false;
    }

    if (!is_finite(config.smoothing_alpha) ||
        !(config.smoothing_alpha > 0.0f && config.smoothing_alpha <= 1.0f)) {
        error = "smoothing_alpha must satisfy 0 < alpha <= 1";
        return false;
    }

    const float confidences[] = {
        config.min_hand_detection_confidence,
        config.min_hand_presence_confidence,
        config.min_tracking_confidence,
    };
    for (float confidence : confidences) {
        if (!is_finite(confidence) || confidence < 0.0f || confidence > 1.0f) {
            error = "confidence thresholds must be in [0, 1]";
            return false;
        }
    }
    return true;
}

bool read_float_attribute(PyObject* object, const char* name, float& value, std::string& error) {
    PyRef attribute(PyObject_GetAttrString(object, name));
    if (attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    const double converted = PyFloat_AsDouble(attribute.get());
    if (converted == -1.0 && PyErr_Occurred()) {
        error = consume_python_exception(nullptr);
        return false;
    }
    if (!std::isfinite(converted)) {
        error = std::string("Python returned a non-finite value for ") + name;
        return false;
    }
    value = static_cast<float>(converted);
    return true;
}

bool parse_result(PyObject* object, hand_index_result* result, std::string& error) {
    PyRef valid_attribute(PyObject_GetAttrString(object, "valid"));
    if (valid_attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    const int valid = PyObject_IsTrue(valid_attribute.get());
    if (valid < 0) {
        error = consume_python_exception(nullptr);
        return false;
    }

    PyRef landmark_attribute(PyObject_GetAttrString(object, "landmark_index"));
    if (landmark_attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    const long landmark = PyLong_AsLong(landmark_attribute.get());
    if (landmark == -1 && PyErr_Occurred()) {
        error = consume_python_exception(nullptr);
        return false;
    }

    if (valid == 0) {
        return true;
    }

    float x = 0.0f;
    float y = 0.0f;
    float camera_x = 0.0f;
    float camera_y = 0.0f;
    if (!read_float_attribute(object, "x", x, error) ||
        !read_float_attribute(object, "y", y, error) ||
        !read_float_attribute(object, "camera_x", camera_x, error) ||
        !read_float_attribute(object, "camera_y", camera_y, error)) {
        return false;
    }

    result->valid = 1;
    result->status = HAND_INDEX_STATUS_TRACKED;
    result->landmark_index = static_cast<int32_t>(landmark);
    result->x = x;
    result->y = y;
    result->camera_x = camera_x;
    result->camera_y = camera_y;
    return true;
}

PyObject* make_frame(
    PyObject* numpy_module,
    PyObject* numpy_uint8,
    const uint8_t* data,
    int32_t width,
    int32_t height,
    int32_t stride_bytes,
    std::string& error) {
    const size_t row_bytes = static_cast<size_t>(width) * 3u;
    const size_t total_bytes = row_bytes * static_cast<size_t>(height);
    if (total_bytes > static_cast<size_t>(std::numeric_limits<Py_ssize_t>::max())) {
        error = "Frame is too large for Python";
        return nullptr;
    }

    PyObject* buffer_raw =
        PyByteArray_FromStringAndSize(nullptr, static_cast<Py_ssize_t>(total_bytes));
    if (buffer_raw == nullptr) {
        error = consume_python_exception(nullptr);
        return nullptr;
    }
    PyRef buffer(buffer_raw);
    char* destination = PyByteArray_AS_STRING(buffer.get());
    for (int32_t row = 0; row < height; ++row) {
        std::memcpy(
            destination + static_cast<size_t>(row) * row_bytes,
            data + static_cast<size_t>(row) * static_cast<size_t>(stride_bytes),
            row_bytes);
    }

    PyRef flat(PyObject_CallMethod(
        numpy_module, "frombuffer", "OO", buffer.get(), numpy_uint8));
    if (flat.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return nullptr;
    }

    PyRef frame(PyObject_CallMethod(
        flat.get(), "reshape", "iii", height, width, 3));
    if (frame.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return nullptr;
    }
    return frame.release();
}

}  // namespace

struct hand_index_tracker {
    PyObject* py_tracker = nullptr;
    PyObject* numpy_module = nullptr;
    PyObject* numpy_uint8 = nullptr;
    std::mutex mutex;
    /* Combined-API state (unused by the legacy hand_index_* view). */
    double rejection_threshold = 0.75;
    int32_t debounce_frames = 5;
    int32_t pending_label = -1;
    int32_t pending_count = 0;
    int32_t stable_label = -1;
};

extern "C" {

const char* HAND_INDEX_CALL hand_index_version(void) {
    return kVersion;
}

uint32_t HAND_INDEX_CALL hand_index_abi_version(void) {
    return HAND_INDEX_ABI_VERSION;
}

const char* HAND_INDEX_CALL hand_index_error_string(hand_index_error error) {
    switch (error) {
        case HAND_INDEX_OK:
            return "OK";
        case HAND_INDEX_ERROR_INVALID_ARGUMENT:
            return "INVALID_ARGUMENT";
        case HAND_INDEX_ERROR_PYTHON:
            return "PYTHON_ERROR";
        case HAND_INDEX_ERROR_MODEL:
            return "MODEL_ERROR";
        case HAND_INDEX_ERROR_CLOSED:
            return "CLOSED";
        case HAND_INDEX_ERROR_INTERNAL:
            return "INTERNAL_ERROR";
        default:
            return "UNKNOWN_ERROR";
    }
}

void HAND_INDEX_CALL hand_index_config_default(hand_index_config* config) {
    if (config == nullptr) {
        return;
    }
    std::memset(config, 0, sizeof(*config));
    config->struct_size = sizeof(hand_index_config);
    config->abi_version = HAND_INDEX_ABI_VERSION;
    config->tracking_region[0] = 0.0f;
    config->tracking_region[1] = 0.0f;
    config->tracking_region[2] = 1.0f;
    config->tracking_region[3] = 1.0f;
    config->smoothing_alpha = 0.35f;
    config->min_hand_detection_confidence = 0.3f;
    config->min_hand_presence_confidence = 0.3f;
    config->min_tracking_confidence = 0.3f;
}

void HAND_INDEX_CALL hand_index_result_init(hand_index_result* result) {
    if (result == nullptr) {
        return;
    }
    std::memset(result, 0, sizeof(*result));
    result->struct_size = sizeof(hand_index_result);
    mark_lost(result);
}

hand_index_error HAND_INDEX_CALL hand_index_create(
    const hand_index_config* supplied_config,
    hand_index_tracker** out_tracker,
    char* error_message,
    size_t error_message_capacity) {
    if (error_message != nullptr && error_message_capacity > 0) {
        error_message[0] = '\0';
    }
    if (out_tracker == nullptr) {
        write_error(error_message, error_message_capacity, "out_tracker must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    *out_tracker = nullptr;

    hand_index_config default_config;
    hand_index_config_default(&default_config);
    const hand_index_config& config = (supplied_config != nullptr) ? *supplied_config : default_config;

    if (config.struct_size < sizeof(hand_index_config)) {
        write_error(
            error_message,
            error_message_capacity,
            "hand_index_config.struct_size is smaller than the current ABI");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    std::string error;
    if (!validate_config(config, error)) {
        write_error(error_message, error_message_capacity, error);
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    std::lock_guard<std::mutex> runtime_lock(g_runtime_mutex);
    if (!ensure_python(config, error)) {
        write_error(error_message, error_message_capacity, error);
        return HAND_INDEX_ERROR_PYTHON;
    }

    {
        GilGuard gil;
        PyErr_Clear();

        if (!add_sys_path(config.site_packages_dir, error) ||
            !add_sys_path(config.python_dir, error) ||
            !process_site_dir(config.site_packages_dir, error)) {
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef numpy_module(PyImport_ImportModule("numpy"));
        if (numpy_module.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            print_python_environment();
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        PyRef numpy_uint8(PyObject_GetAttrString(numpy_module.get(), "uint8"));
        if (numpy_uint8.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef module(PyImport_ImportModule("combined_hands"));
        if (module.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            print_python_environment();
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        PyRef tracker_class(PyObject_GetAttrString(module.get(), "CombinedHands"));
        if (tracker_class.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef args(PyTuple_New(0));
        PyRef kwargs(PyDict_New());
        PyRef region(Py_BuildValue(
            "(ffff)",
            config.tracking_region[0],
            config.tracking_region[1],
            config.tracking_region[2],
            config.tracking_region[3]));
        if (args.get() == nullptr || kwargs.get() == nullptr || region.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef model_object;
        PyObject* model_value = Py_None;
        if (config.model_path != nullptr && config.model_path[0] != '\0') {
            model_object = PyRef(PyUnicode_DecodeFSDefault(config.model_path));
            if (model_object.get() == nullptr) {
                error = consume_python_exception(nullptr);
                write_error(error_message, error_message_capacity, error);
                return HAND_INDEX_ERROR_PYTHON;
            }
            model_value = model_object.get();
        }

        if (PyDict_SetItemString(kwargs.get(), "model_path", model_value) < 0 ||
            PyDict_SetItemString(kwargs.get(), "tracking_region", region.get()) < 0 ||
            !set_float_kwarg(kwargs.get(), "smoothing_alpha", config.smoothing_alpha, error) ||
            !set_float_kwarg(
                kwargs.get(),
                "min_hand_detection_confidence",
                config.min_hand_detection_confidence,
                error) ||
            !set_float_kwarg(
                kwargs.get(),
                "min_hand_presence_confidence",
                config.min_hand_presence_confidence,
                error) ||
            !set_float_kwarg(
                kwargs.get(),
                "min_tracking_confidence",
                config.min_tracking_confidence,
                error)) {
            if (error.empty()) {
                error = consume_python_exception(nullptr);
            }
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef tracker_object(PyObject_Call(tracker_class.get(), args.get(), kwargs.get()));
        if (tracker_object.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        hand_index_tracker* tracker = new (std::nothrow) hand_index_tracker();
        if (tracker == nullptr) {
            write_error(error_message, error_message_capacity, "Out of memory");
            return HAND_INDEX_ERROR_INTERNAL;
        }

        tracker->py_tracker = tracker_object.release();
        tracker->numpy_module = numpy_module.release();
        tracker->numpy_uint8 = numpy_uint8.release();
        *out_tracker = tracker;
    }

    return HAND_INDEX_OK;
}

hand_index_error HAND_INDEX_CALL hand_index_process_bgr(
    hand_index_tracker* tracker,
    const uint8_t* bgr_data,
    int32_t width,
    int32_t height,
    int32_t stride_bytes,
    hand_index_result* out_result,
    char* error_message,
    size_t error_message_capacity) {
    if (error_message != nullptr && error_message_capacity > 0) {
        error_message[0] = '\0';
    }
    if (out_result == nullptr) {
        write_error(error_message, error_message_capacity, "out_result must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (out_result->struct_size < sizeof(hand_index_result)) {
        write_error(
            error_message,
            error_message_capacity,
            "hand_index_result.struct_size is smaller than the current ABI");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    hand_index_result_init(out_result);

    if (tracker == nullptr) {
        write_error(error_message, error_message_capacity, "tracker must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (bgr_data == nullptr) {
        write_error(error_message, error_message_capacity, "bgr_data must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (width <= 0 || height <= 0) {
        write_error(error_message, error_message_capacity, "width and height must be positive");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    const int64_t minimum_stride = static_cast<int64_t>(width) * 3;
    int64_t effective_stride = (stride_bytes == 0) ? minimum_stride : stride_bytes;
    if (effective_stride < minimum_stride ||
        effective_stride > static_cast<int64_t>(std::numeric_limits<int32_t>::max())) {
        write_error(
            error_message,
            error_message_capacity,
            "stride_bytes must be 0 or at least width * 3");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    const uint64_t row_bytes = static_cast<uint64_t>(width) * 3u;
    const uint64_t total_bytes = row_bytes * static_cast<uint64_t>(height);
    if (total_bytes > static_cast<uint64_t>(std::numeric_limits<Py_ssize_t>::max())) {
        write_error(error_message, error_message_capacity, "Frame is too large for Python");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    if (!Py_IsInitialized()) {
        write_error(error_message, error_message_capacity, "Python runtime is not initialized");
        return HAND_INDEX_ERROR_CLOSED;
    }

    std::lock_guard<std::mutex> tracker_lock(tracker->mutex);
    {
        GilGuard gil;
        PyErr_Clear();

        if (tracker->py_tracker == nullptr) {
            write_error(error_message, error_message_capacity, "Tracker is closed");
            return HAND_INDEX_ERROR_CLOSED;
        }

        std::string error;
        PyRef frame(make_frame(
            tracker->numpy_module,
            tracker->numpy_uint8,
            bgr_data,
            width,
            height,
            static_cast<int32_t>(effective_stride),
            error));
        if (frame.get() == nullptr) {
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef track_method(PyObject_GetAttrString(tracker->py_tracker, "track"));
        if (track_method.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef tracking_result(PyObject_CallOneArg(track_method.get(), frame.get()));
        if (tracking_result.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        if (!parse_result(tracking_result.get(), out_result, error)) {
            mark_lost(out_result);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
    }

    return HAND_INDEX_OK;
}

void HAND_INDEX_CALL hand_index_destroy(hand_index_tracker* tracker) {
    if (tracker == nullptr) {
        return;
    }
    if (!Py_IsInitialized()) {
        delete tracker;
        return;
    }

    {
        std::lock_guard<std::mutex> tracker_lock(tracker->mutex);
        GilGuard gil;
        if (tracker->py_tracker != nullptr) {
            PyRef close_method(PyObject_GetAttrString(tracker->py_tracker, "close"));
            if (close_method.get() != nullptr) {
                PyRef close_result(PyObject_CallNoArgs(close_method.get()));
                if (close_result.get() == nullptr) {
                    PyErr_Clear();
                }
            } else {
                PyErr_Clear();
            }
        }
        Py_XDECREF(tracker->py_tracker);
        Py_XDECREF(tracker->numpy_module);
        Py_XDECREF(tracker->numpy_uint8);
        tracker->py_tracker = nullptr;
        tracker->numpy_module = nullptr;
        tracker->numpy_uint8 = nullptr;
    }

    delete tracker;
}

}  // extern "C"

namespace {

bool set_int_kwarg(PyObject* kwargs, const char* name, long value, std::string& error) {
    PyRef object(PyLong_FromLong(value));
    if (object.get() == nullptr) {
        bool ignored = false;
        error = consume_python_exception(&ignored);
        return false;
    }
    if (PyDict_SetItemString(kwargs, name, object.get()) < 0) {
        bool ignored = false;
        error = consume_python_exception(&ignored);
        return false;
    }
    return true;
}

hand_index_config to_legacy_config(const hand_combined_config& config) {
    hand_index_config legacy;
    hand_index_config_default(&legacy);
    legacy.python_dir = config.python_dir;
    legacy.site_packages_dir = config.site_packages_dir;
    legacy.model_path = config.model_path;
    for (int i = 0; i < 4; ++i) legacy.tracking_region[i] = config.tracking_region[i];
    legacy.smoothing_alpha = config.smoothing_alpha;
    legacy.min_hand_detection_confidence = config.min_hand_detection_confidence;
    legacy.min_hand_presence_confidence = config.min_hand_presence_confidence;
    legacy.min_tracking_confidence = config.min_tracking_confidence;
    return legacy;
}

bool read_double_attribute(PyObject* object, const char* name, double& value, std::string& error) {
    PyRef attribute(PyObject_GetAttrString(object, name));
    if (attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    const double converted = PyFloat_AsDouble(attribute.get());
    if (converted == -1.0 && PyErr_Occurred()) {
        error = consume_python_exception(nullptr);
        return false;
    }
    if (!std::isfinite(converted)) {
        error = std::string("Python returned a non-finite value for ") + name;
        return false;
    }
    value = converted;
    return true;
}

bool read_int_attribute(PyObject* object, const char* name, int32_t& value, std::string& error) {
    PyRef attribute(PyObject_GetAttrString(object, name));
    if (attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    const long converted = PyLong_AsLong(attribute.get());
    if (converted == -1 && PyErr_Occurred()) {
        error = consume_python_exception(nullptr);
        return false;
    }
    value = static_cast<int32_t>(converted);
    return true;
}

bool read_double_sequence(PyObject* object, const char* name, double* out,
                          int count, std::string& error) {
    PyRef attribute(PyObject_GetAttrString(object, name));
    if (attribute.get() == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    PyObject* sequence = PySequence_Fast(attribute.get(), "expected a sequence");
    if (sequence == nullptr) {
        error = consume_python_exception(nullptr);
        return false;
    }
    PyRef owner(sequence);
    if (PySequence_Fast_GET_SIZE(sequence) != count) {
        error = std::string(name) + " has the wrong length";
        return false;
    }
    for (int i = 0; i < count; ++i) {
        PyObject* item = PySequence_Fast_GET_ITEM(sequence, i);
        const double value = PyFloat_AsDouble(item);
        if (value == -1.0 && PyErr_Occurred()) {
            error = consume_python_exception(nullptr);
            return false;
        }
        if (!std::isfinite(value)) {
            error = std::string(name) + " contains a non-finite value";
            return false;
        }
        out[i] = value;
    }
    return true;
}

void update_gesture_label(hand_index_tracker* tracker, const double* p,
                          hand_combined_result* result) {
    int top = 0;
    double best = p[0];
    for (int i = 1; i < 7; ++i) {
        if (p[i] > best) {
            best = p[i];
            top = i;
        }
    }
    if (best < tracker->rejection_threshold) top = 0;  // no_gesture rejection
    const int frames = tracker->debounce_frames > 0 ? tracker->debounce_frames : 1;
    if (top == tracker->pending_label) {
        ++tracker->pending_count;
    } else {
        tracker->pending_label = top;
        tracker->pending_count = 1;
    }
    if (tracker->pending_count >= frames) tracker->stable_label = top;
    result->gesture_label = tracker->stable_label;
    result->gesture_confidence = result->gesture_label >= 0 ? p[result->gesture_label] : 0.0;
}

}  // namespace

extern "C" {

const char* HAND_COMBINED_CALL hand_combined_version(void) {
    return "1.0.0";
}

uint32_t HAND_COMBINED_CALL hand_combined_abi_version(void) {
    return HAND_COMBINED_ABI_VERSION;
}

const char* HAND_COMBINED_CALL hand_combined_error_string(hand_index_error error) {
    return hand_index_error_string(error);
}

void HAND_COMBINED_CALL hand_combined_config_default(hand_combined_config* config) {
    if (config == nullptr) return;
    std::memset(config, 0, sizeof(*config));
    config->struct_size = sizeof(*config);
    config->abi_version = HAND_COMBINED_ABI_VERSION;
    config->python_dir = nullptr;
    config->site_packages_dir = nullptr;
    config->model_path = nullptr;
    config->tracking_region[0] = 0.0f;
    config->tracking_region[1] = 0.0f;
    config->tracking_region[2] = 1.0f;
    config->tracking_region[3] = 1.0f;
    config->smoothing_alpha = 0.35f;
    config->min_hand_detection_confidence = 0.2f;
    config->min_hand_presence_confidence = 0.2f;
    config->min_tracking_confidence = 0.5f;
    config->gesture_hand = HAND_COMBINED_LEFT;
    config->tracking_hand = HAND_COMBINED_RIGHT;
    config->rejection_threshold = 0.75;
    config->debounce_frames = 5;
}

void HAND_COMBINED_CALL hand_combined_result_init(hand_combined_result* result) {
    if (result == nullptr) return;
    std::memset(result, 0, sizeof(*result));
    result->struct_size = sizeof(*result);
    result->gesture_label = -1;
    result->x = result->y = -1.0;
    result->camera_x = result->camera_y = -1.0;
    result->status = HAND_INDEX_STATUS_LOST;
}

hand_index_error HAND_COMBINED_CALL hand_combined_create(
    const hand_combined_config* supplied_config,
    hand_combined_tracker** out_tracker,
    char* error_message,
    size_t error_message_capacity) {
    if (error_message != nullptr && error_message_capacity > 0) error_message[0] = '\0';
    if (out_tracker == nullptr) {
        write_error(error_message, error_message_capacity, "out_tracker must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    *out_tracker = nullptr;

    hand_combined_config defaults;
    hand_combined_config_default(&defaults);
    const hand_combined_config& config = supplied_config != nullptr ? *supplied_config : defaults;
    if (config.struct_size < sizeof(hand_combined_config)) {
        write_error(error_message, error_message_capacity,
                    "hand_combined_config.struct_size is smaller than the current ABI");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (config.abi_version != HAND_COMBINED_ABI_VERSION) {
        write_error(error_message, error_message_capacity,
                    "Unsupported hand_combined_config ABI version");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (config.gesture_hand < 0 || config.gesture_hand > 2 ||
        config.tracking_hand < 0 || config.tracking_hand > 2) {
        write_error(error_message, error_message_capacity,
                    "gesture_hand and tracking_hand must be 0 (auto), 1 (left), or 2 (right)");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (!std::isfinite(config.rejection_threshold) || config.rejection_threshold < 0.0 ||
        config.rejection_threshold > 1.0 || config.debounce_frames < 0) {
        write_error(error_message, error_message_capacity,
                    "rejection_threshold must be in [0,1] and debounce_frames >= 0");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    const hand_index_config legacy = to_legacy_config(config);
    std::string error;
    if (!validate_config(legacy, error)) {
        write_error(error_message, error_message_capacity, error);
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }

    std::lock_guard<std::mutex> runtime_lock(g_runtime_mutex);
    if (!ensure_python(legacy, error)) {
        write_error(error_message, error_message_capacity, error);
        return HAND_INDEX_ERROR_PYTHON;
    }
    {
        GilGuard gil;
        PyErr_Clear();
        if (!add_sys_path(config.site_packages_dir, error) ||
            !add_sys_path(config.python_dir, error) ||
            !process_site_dir(config.site_packages_dir, error)) {
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef numpy_module(PyImport_ImportModule("numpy"));
        if (numpy_module.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            print_python_environment();
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }
        PyRef numpy_uint8(PyObject_GetAttrString(numpy_module.get(), "uint8"));
        if (numpy_uint8.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef module(PyImport_ImportModule("combined_hands"));
        if (module.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            print_python_environment();
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }
        PyRef tracker_class(PyObject_GetAttrString(module.get(), "CombinedHands"));
        if (tracker_class.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }

        PyRef args(PyTuple_New(0));
        PyRef kwargs(PyDict_New());
        PyRef region(Py_BuildValue("(ffff)", config.tracking_region[0], config.tracking_region[1],
                                   config.tracking_region[2], config.tracking_region[3]));
        if (args.get() == nullptr || kwargs.get() == nullptr || region.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef model_object;
        PyObject* model_value = Py_None;
        if (config.model_path != nullptr && config.model_path[0] != '\0') {
            model_object = PyRef(PyUnicode_DecodeFSDefault(config.model_path));
            if (model_object.get() == nullptr) {
                error = consume_python_exception(nullptr);
                write_error(error_message, error_message_capacity, error);
                return HAND_INDEX_ERROR_PYTHON;
            }
            model_value = model_object.get();
        }
        if (PyDict_SetItemString(kwargs.get(), "model_path", model_value) < 0 ||
            PyDict_SetItemString(kwargs.get(), "tracking_region", region.get()) < 0 ||
            !set_float_kwarg(kwargs.get(), "smoothing_alpha", config.smoothing_alpha, error) ||
            !set_float_kwarg(kwargs.get(), "min_hand_detection_confidence",
                             config.min_hand_detection_confidence, error) ||
            !set_float_kwarg(kwargs.get(), "min_hand_presence_confidence",
                             config.min_hand_presence_confidence, error) ||
            !set_float_kwarg(kwargs.get(), "min_tracking_confidence",
                             config.min_tracking_confidence, error) ||
            !set_int_kwarg(kwargs.get(), "gesture_hand", config.gesture_hand, error) ||
            !set_int_kwarg(kwargs.get(), "tracking_hand", config.tracking_hand, error)) {
            if (error.empty()) error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef tracker_object(PyObject_Call(tracker_class.get(), args.get(), kwargs.get()));
        if (tracker_object.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            print_python_environment();
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        hand_index_tracker* tracker = new (std::nothrow) hand_index_tracker();
        if (tracker == nullptr) {
            write_error(error_message, error_message_capacity, "Out of memory");
            return HAND_INDEX_ERROR_INTERNAL;
        }
        tracker->py_tracker = tracker_object.release();
        tracker->numpy_module = numpy_module.release();
        tracker->numpy_uint8 = numpy_uint8.release();
        tracker->rejection_threshold = config.rejection_threshold;
        tracker->debounce_frames = config.debounce_frames;
        tracker->pending_label = 0;
        tracker->pending_count = 0;
        tracker->stable_label = 0;
        *out_tracker = tracker;
    }
    return HAND_INDEX_OK;
}

hand_index_error HAND_COMBINED_CALL hand_combined_process_bgr(
    hand_combined_tracker* tracker,
    const uint8_t* bgr_data,
    int32_t width,
    int32_t height,
    int32_t stride_bytes,
    hand_combined_result* out_result,
    char* error_message,
    size_t error_message_capacity) {
    if (error_message != nullptr && error_message_capacity > 0) error_message[0] = '\0';
    if (out_result == nullptr) {
        write_error(error_message, error_message_capacity, "out_result must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (out_result->struct_size < sizeof(hand_combined_result)) {
        write_error(error_message, error_message_capacity,
                    "hand_combined_result.struct_size is smaller than the current ABI");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    if (tracker == nullptr) {
        write_error(error_message, error_message_capacity, "tracker must not be null");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    const int32_t effective_stride = stride_bytes == 0 ? width * 3 : stride_bytes;
    if (bgr_data == nullptr || width <= 0 || height <= 0 || effective_stride < width * 3) {
        write_error(error_message, error_message_capacity,
                    "invalid frame dimensions, stride, or bgr_data");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    hand_combined_result_init(out_result);

    std::string error;
    {
        std::lock_guard<std::mutex> tracker_lock(tracker->mutex);
        GilGuard gil;
        PyErr_Clear();
        PyRef frame(make_frame(tracker->numpy_module, tracker->numpy_uint8, bgr_data,
                               width, height, effective_stride, error));
        if (frame.get() == nullptr) {
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef method(PyObject_GetAttrString(tracker->py_tracker, "process_frame"));
        if (method.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef combined_result(PyObject_CallOneArg(method.get(), frame.get()));
        if (combined_result.get() == nullptr) {
            bool model_error = false;
            error = consume_python_exception(&model_error);
            write_error(error_message, error_message_capacity, error);
            return model_error ? HAND_INDEX_ERROR_MODEL : HAND_INDEX_ERROR_PYTHON;
        }

        PyRef valid_attribute(PyObject_GetAttrString(combined_result.get(), "valid"));
        if (valid_attribute.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        const int gesture_valid = PyObject_IsTrue(valid_attribute.get());
        if (gesture_valid < 0) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        out_result->gesture_valid = gesture_valid;

        if (gesture_valid) {
            double features[24] = {};
            if (!read_double_sequence(combined_result.get(), "features", features, 24, error)) {
                write_error(error_message, error_message_capacity, error);
                return HAND_INDEX_ERROR_PYTHON;
            }
            union GestureEntry entry[24];
            for (int i = 0; i < 24; ++i) entry[i].fvalue = features[i];
            double probabilities[7] = {};
            predict(entry, 0, probabilities);
            for (int i = 0; i < 7; ++i) out_result->p[i] = probabilities[i];
            update_gesture_label(tracker, probabilities, out_result);
        } else {
            /* Gesture hand absent: never keep the previous label. Report an
             * explicit NO HAND sentinel and reset debounce so recovery is clean. */
            for (int i = 0; i < 7; ++i) out_result->p[i] = i == 0 ? 1.0 : 0.0;
            tracker->pending_label = -1;
            tracker->pending_count = 0;
            tracker->stable_label = -1;
            out_result->gesture_label = -1;
            out_result->gesture_confidence = 0.0;
        }

        int32_t gesture_hand = 0, tracking_hand = 0;
        double x = -1.0, y = -1.0, camera_x = -1.0, camera_y = -1.0;
        if (!read_int_attribute(combined_result.get(), "gesture_hand", gesture_hand, error) ||
            !read_int_attribute(combined_result.get(), "tracking_hand", tracking_hand, error) ||
            !read_double_attribute(combined_result.get(), "x", x, error) ||
            !read_double_attribute(combined_result.get(), "y", y, error) ||
            !read_double_attribute(combined_result.get(), "camera_x", camera_x, error) ||
            !read_double_attribute(combined_result.get(), "camera_y", camera_y, error)) {
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        PyRef pointer_valid_attribute(PyObject_GetAttrString(combined_result.get(), "pointer_valid"));
        if (pointer_valid_attribute.get() == nullptr) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        const int pointer_valid = PyObject_IsTrue(pointer_valid_attribute.get());
        if (pointer_valid < 0) {
            error = consume_python_exception(nullptr);
            write_error(error_message, error_message_capacity, error);
            return HAND_INDEX_ERROR_PYTHON;
        }
        out_result->gesture_hand = gesture_hand;
        out_result->tracking_hand = pointer_valid ? tracking_hand : 0;
        out_result->pointer_valid = pointer_valid;
        out_result->x = pointer_valid ? x : -1.0;
        out_result->y = pointer_valid ? y : -1.0;
        out_result->camera_x = pointer_valid ? camera_x : -1.0;
        out_result->camera_y = pointer_valid ? camera_y : -1.0;
        out_result->status = pointer_valid ? HAND_INDEX_STATUS_TRACKED : HAND_INDEX_STATUS_LOST;
    }
    return HAND_INDEX_OK;
}

hand_index_error HAND_COMBINED_CALL hand_combined_predict_features(
    const double* features,
    int32_t feature_count,
    double* out_probabilities,
    char* error_message,
    size_t error_message_capacity) {
    if (error_message != nullptr && error_message_capacity > 0) error_message[0] = '\0';
    if (features == nullptr || out_probabilities == nullptr || feature_count != 24) {
        write_error(error_message, error_message_capacity,
                    "features must point to 24 doubles and out_probabilities to 7 doubles");
        return HAND_INDEX_ERROR_INVALID_ARGUMENT;
    }
    union GestureEntry entry[24];
    for (int i = 0; i < 24; ++i) {
        if (!std::isfinite(features[i])) {
            write_error(error_message, error_message_capacity, "features must be finite");
            return HAND_INDEX_ERROR_INVALID_ARGUMENT;
        }
        entry[i].fvalue = features[i];
    }
    double probabilities[7] = {};
    predict(entry, 0, probabilities);
    for (int i = 0; i < 7; ++i) out_probabilities[i] = probabilities[i];
    return HAND_INDEX_OK;
}

void HAND_COMBINED_CALL hand_combined_destroy(hand_combined_tracker* tracker) {
    hand_index_destroy(reinterpret_cast<hand_index_tracker*>(tracker));
}

}  // extern "C"

