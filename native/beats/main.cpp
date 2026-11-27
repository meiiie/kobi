#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <limits>
#include <vector>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#include <openvino/openvino.hpp>
#include "kaldi-native-fbank/csrc/feature-fbank.h"
#include "kaldi-native-fbank/csrc/feature-window.h"

// Same input contract as the file and WebRTC detectors: PCM16 mono, 16 kHz.
constexpr int samples = 32000;
constexpr int bins = 128;

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
    if (argc != 3 || std::wstring(argv[2]) != L"--beats-worker") return 2;
#else
int main(int argc, char** argv) {
    if (argc != 3 || std::string(argv[2]) != "--beats-worker") return 2;
#endif
    try {
#ifdef _WIN32
        if (_setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
#endif
        knf::FbankOptions options;
        options.frame_opts.dither = 0;
        options.frame_opts.window_type = "povey";
        options.mel_opts.num_bins = bins;
        knf::FbankComputer fbank(options);
        knf::FeatureWindowFunction taper(options.frame_opts);
        const int frames = knf::NumFrames(samples, options.frame_opts, false);
        ov::Core core;
        auto model = core.read_model(argv[1]);
        const ov::Shape shape{1, static_cast<size_t>(frames), bins};
        auto compiled = core.compile_model(model, "CPU", ov::inference_num_threads(4));
        auto request = compiled.create_infer_request();
        ov::Tensor tensor(ov::element::f32, shape);
        request.set_input_tensor(tensor);
        float* features = tensor.data<float>();
        std::array<int16_t, samples> pcm;
        std::vector<float> wave(samples), window;
        std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
        while (std::cin.read(reinterpret_cast<char*>(pcm.data()), sizeof(pcm))) {
            std::copy(pcm.begin(), pcm.end(), wave.begin());
            for (int i = 0; i < frames; ++i) {
                std::fill(window.begin(), window.end(), 0.0f);
                knf::ExtractWindow(0, wave, i, options.frame_opts, taper, &window, nullptr);
                float* row = features + i * bins;
                fbank.Compute(0, 1, &window, row);
                for (int b = 0; b < bins; ++b) row[b] = (row[b] - 15.41663f) / (2 * 6.55582f);
            }
            request.infer();
            const float score = request.get_output_tensor().data<const float>()[0];
            if (!std::isfinite(score) || score < 0 || score > 1) return 3;
            std::cout << score << '\n' << std::flush;
        }
        return std::cin.eof() && std::cin.gcount() == 0 ? 0 : 2;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
