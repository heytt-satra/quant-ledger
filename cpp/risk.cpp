#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <algorithm>
#include <cmath>
#include <span>
#include <stdexcept>

namespace py = pybind11;
using Vector = py::array_t<double, py::array::c_style | py::array::forcecast>;

// Initial capital is a real high-water mark, even if session one loses money.
static py::tuple path_stats(const Vector& nav, double initial) {
    if (nav.ndim() != 1 || !nav.size() || !std::isfinite(initial) || initial <= 0)
        throw std::invalid_argument("expected a nonempty path and positive capital");
    const std::span<const double> values(nav.data(), static_cast<size_t>(nav.size()));
    py::array_t<double> returns(nav.size()), drawdowns(nav.size());
    auto* r = returns.mutable_data();
    auto* d = drawdowns.mutable_data();
    double previous = initial, peak = initial, mean = 0, m2 = 0;
    {
        py::gil_scoped_release release;
        for (size_t i = 0; i < values.size(); ++i) {
            const double value = values[i];
            if (!std::isfinite(value) || value <= 0)
                throw std::invalid_argument("NAV must be finite and positive");
            peak = std::max(peak, value);
            d[i] = value / peak - 1;
            r[i] = value / previous - 1;
            if (!std::isfinite(r[i])) throw std::overflow_error("return overflow");
            const double delta = r[i] - mean;
            mean += delta / static_cast<double>(i + 1);
            m2 += delta * (r[i] - mean);
            previous = value;
        }
    }
    const double sd = values.size() > 1 ? std::sqrt(m2 / (values.size() - 1)) : 0;
    return py::make_tuple(returns, drawdowns, mean, sd);
}

PYBIND11_MODULE(_native, module) {
    module.def("path_stats", &path_stats, py::arg("nav"), py::arg("initial"),
               "Simple returns, underwater path, mean and sample deviation via Welford.");
}
