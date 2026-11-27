cmake_minimum_required(VERSION 3.20)
project(KoBiBeats LANGUAGES C CXX)
include(FetchContent)
find_package(OpenVINO REQUIRED COMPONENTS Runtime)
FetchContent_Declare(fbank GIT_REPOSITORY https://github.com/csukuangfj/kaldi-native-fbank.git
  GIT_TAG 975cfac28613c7eb5a0a1022520a362718360871 SOURCE_SUBDIR no-auto-build)
FetchContent_Declare(fft GIT_REPOSITORY https://github.com/mborgerding/kissfft.git
  GIT_TAG febd4caeed32e33ad8b2e0bb5ea77542c40f18ec SOURCE_SUBDIR no-auto-build)
FetchContent_MakeAvailable(fbank fft)
set(knf "${fbank_SOURCE_DIR}/kaldi-native-fbank/csrc")
add_executable(kobi-beats main.cpp
  "${knf}/feature-fbank.cc" "${knf}/feature-functions.cc" "${knf}/feature-window.cc"
  "${knf}/mel-computations.cc" "${knf}/kaldi-math.cc" "${knf}/rfft.cc"
  "${fft_SOURCE_DIR}/kiss_fft.c" "${fft_SOURCE_DIR}/kiss_fftr.c")
target_compile_features(kobi-beats PRIVATE cxx_std_17)
target_include_directories(kobi-beats PRIVATE "${fbank_SOURCE_DIR}" "${fft_SOURCE_DIR}")
target_link_libraries(kobi-beats PRIVATE openvino::runtime)
install(TARGETS kobi-beats RUNTIME DESTINATION .)
install(FILES "${fbank_SOURCE_DIR}/LICENSE" DESTINATION licenses RENAME kaldi-native-fbank.txt)
install(FILES "${fft_SOURCE_DIR}/COPYING" "${fft_SOURCE_DIR}/LICENSES/BSD-3-Clause" DESTINATION licenses)
