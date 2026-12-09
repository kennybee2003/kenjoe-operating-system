#include <iostream>
#include <vector>
#include <string>
#include <string_view>
#include <chrono>
#include <thread>
#include <atomic>
#include <format>
#include <cmath>

// ============================================================================
// 1. TRANSPARENT PIKPIKO LAYERED 2D MATRIX
// ============================================================================
class PikpikoLayer {
public:
    PikpikoLayer(size_t rows, size_t cols, int z_index, std::string_view name)
        : rows_(rows), cols_(cols), z_index_(z_index), name_(name), buffer_(rows * cols, ' ') {}

    void stamp(size_t r, size_t c, std::string_view text) {
        if (r >= rows_) return;
        for (size_t i = 0; i < text.size() && (c + i) < cols_; ++i) {
            buffer_[r * cols_ + (c + i)] = text[i];
        }
    }

    char at(size_t r, size_t c) const {
        return (r < rows_ && c < cols_) ? buffer_[r * cols_ + c] : ' ';
    }

    int z_index() const { return z_index_; }
    const std::string& name() const { return name_; }

private:
    size_t rows_;
    size_t cols_;
    int z_index_;
    std::string name_;
    std::vector<char> buffer_;
};

// ============================================================================
// 2. OVERLAPPING COMPOSITOR & MOVING OVERLAY RENDERER
// ============================================================================
class PikpikoCompositor {
public:
    void add_layer(PikpikoLayer layer) {
        layers_.push_back(std::move(layer));
        // Sort layers by z_index to handle overlapping transparency order
        std::sort(layers_.begin(), layers_.end(), [](const auto& a, const auto& b) {
            return a.z_index() < b.z_index();
        });
    }

    void render_composite_viewport(size_t rows, size_t cols, double animation_tick) const {
        // Calculate a moving floating overlay coordinate using a sinusoidal wave
        int float_offset_r = static_cast<int>(2.0 + std::sin(animation_tick) * 1.5);
        int float_offset_c = static_cast<int>(15.0 + std::cos(animation_tick) * 8.0);

        std::cout << "+========================================================+\n";
        std::cout << "| CRUCIBLE OS Ω³ // PIKPIKO OVERLAPPING TRANSPARENT HUD  |\n";
        std::cout << "+========================================================+\n";

        for (size_t r = 0; r < rows; ++r) {
            std::cout << "| ";
            for (size_t c = 0; c < cols; ++c) {
                // Determine character by compositing layers from back to front (highest z-index wins if non-space)
                char final_char = '.';
                for (const auto& layer : layers_) {
                    char ch = layer.at(r, c);
                    if (ch != ' ' && ch != '\0') {
                        final_char = ch;
                    }
                }

                // Overlay dynamic moving Pikpiko watermark
                if (r == static_cast<size_t>(float_offset_r) && c >= static_cast<size_t>(float_offset_c) && c < static_cast<size_t>(float_offset_c + 7)) {
                    const char* tag = "[PIK]";
                    final_char = tag[c - float_offset_c];
                }

                std::cout << final_char;
            }
            std::cout << " |\n";
        }
        std::cout << "+----------------------------------------------------+\n";
    }

private:
    std::vector<PikpikoLayer> layers_;
};

// ============================================================================
// MAIN EXECUTION
// ============================================================================
int main() {
    // Layer 0: Background Telemetry Grid (z-index 0)
    PikpikoLayer bg_layer(10, 52, 0, "Background Grid");
    bg_layer.stamp(0, 2, "MULTIVERSE SECTOR 07 // IDLE");
    bg_layer.stamp(2, 2, "PARITY NODE A: 0x8A4F2C91");
    bg_layer.stamp(4, 2, "PARITY NODE B: 0x8A4F2C91");

    // Layer 1: Foreground Active Diagnostic Warning (z-index 10)
    PikpikoLayer fg_layer(10, 52, 10, "Transparent Overlay Card");
    fg_layer.stamp(6, 4, "[TRANSPARENT PIKPIKO OVERLAP ACTIVE]");
    fg_layer.stamp(8, 4, "SPRING BUFFER: DISCHARGED [14.5 RMS]");

    PikpikoCompositor compositor;
    compositor.add_layer(bg_layer);
    compositor.add_layer(fg_layer);

    // Simulate animated moving overlay frames
    for (int step = 0; step < 3; ++step) {
        std::cout << "\n[FRAME " << step + 1 << " - ANIMATION TICK]\n";
        compositor.render_composite_viewport(10, 52, static_cast<double>(step) * 1.2);
        std::this_thread::sleep_for(200ms);
    }

    return 0;
}