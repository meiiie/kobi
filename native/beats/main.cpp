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
    const bool is_beats = argc == 3 && std::wstring(argv[2]) == L"--beats-worker";
    const bool is_sslam = argc == 3 && std::wstring(argv[2]) == L"--sslam-worker";
    if (!is_beats && !is_sslam) return 2;
#else
int main(int argc, char** argv) {
    const bool is_beats = argc == 3 && std::string(argv[2]) == "--beats-worker";
    const bool is_sslam = argc == 3 && std::string(argv[2]) == "--sslam-worker";
    if (!is_beats && !is_sslam) return 2;
#endif
    try {
#ifdef _WIN32
        if (_setmode(_fileno(stdin), _O_BINARY) == -1) return 2;
#endif
        knf::FbankOptions options;
        options.frame_opts.dither = 0;
        options.mel_opts.num_bins = bins;
        if (is_sslam) {
            options.frame_opts.samp_freq = 16000;
            options.frame_opts.frame_shift_ms = 10.0f;
            options.frame_opts.frame_length_ms = 25.0f;
            options.frame_opts.window_type = "hanning";
            options.frame_opts.snip_edges = true;
            options.mel_opts.low_freq = 20.0f;
            options.mel_opts.high_freq = 0.0f;
            options.htk_compat = true;
            options.use_energy = false;
        } else {
            options.frame_opts.window_type = "povey";
        }
        knf::FbankComputer fbank(options);
        knf::FeatureWindowFunction taper(options.frame_opts);
        const int frames = knf::NumFrames(samples, options.frame_opts, false);
        const int target_frames = is_sslam ? 208 : frames;
        ov::Core core;
        auto model = core.read_model(argv[1]);
        const ov::Shape shape = is_sslam
            ? ov::Shape{1, 1, static_cast<size_t>(target_frames), bins}
            : ov::Shape{1, static_cast<size_t>(frames), bins};
        auto compiled = core.compile_model(model, "CPU", ov::inference_num_threads(4));
        auto request = compiled.create_infer_request();
        ov::Tensor tensor(ov::element::f32, shape);
        request.set_input_tensor(tensor);
        float* features = tensor.data<float>();
        std::array<int16_t, samples> pcm;
        std::vector<float> wave(samples), window;
        std::cout << std::setprecision(std::numeric_limits<float>::max_digits10);
        while (std::cin.read(reinterpret_cast<char*>(pcm.data()), sizeof(pcm))) {
            if (is_sslam) {
                double sum = 0.0;
                for (int i = 0; i < samples; ++i) {
                    wave[i] = static_cast<float>(pcm[i]) / 32768.0f;
                    sum += wave[i];
                }
                const float mean = static_cast<float>(sum / samples);
                for (int i = 0; i < samples; ++i) wave[i] -= mean;
                std::fill(features, features + target_frames * bins, 0.0f);
                const int ready = std::min(frames, target_frames);
                for (int i = 0; i < ready; ++i) {
                    std::fill(window.begin(), window.end(), 0.0f);
                    knf::ExtractWindow(0, wave, i, options.frame_opts, taper, &window, nullptr);
                    fbank.Compute(0, 1.0f, &window, features + i * bins);
                }
                for (int j = 0; j < target_frames * bins; ++j) {
                    features[j] = (features[j] + 4.268f) / (2.0f * 4.569f);
                }
            } else {
                std::copy(pcm.begin(), pcm.end(), wave.begin());
                for (int i = 0; i < frames; ++i) {
                    std::fill(window.begin(), window.end(), 0.0f);
                    knf::ExtractWindow(0, wave, i, options.frame_opts, taper, &window, nullptr);
                    float* row = features + i * bins;
                    fbank.Compute(0, 1, &window, row);
                    for (int b = 0; b < bins; ++b) row[b] = (row[b] - 15.41663f) / (2 * 6.55582f);
                }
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
