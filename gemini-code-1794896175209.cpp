#pragma once

#include <atomic>
#include <array>
#include <optional>
#include <cstdint>

struct TelemetryChunk {
    std::uint64_t timestamp_ms;
    std::uint32_t event_type; // 1: Keystroke, 2: Gaze/Iris, 3: Latency Metric
    float metric_value_a;
    float metric_value_b;
};

template <size_t Capacity>
class LockFreeRingBuffer {
    static_assert((Capacity & (Capacity - 1)) == 0, "Capacity must be a power of two.");

private:
    struct Node {
        TelemetryChunk chunk;
    };

    std::array<Node, Capacity> buffer_;
    alignas(64) std::atomic<size_t> head_{0};
    alignas(64) std::atomic<size_t> tail_{0};

public:
    LockFreeRingBuffer() = default;

    bool push(const TelemetryChunk& item) {
        const size_t current_tail = tail_.load(std::memory_order_relaxed);
        const size_t current_head = head_.load(std::memory_order_acquire);

        if ((current_tail - current_head) == Capacity) {
            return false; // Buffer full; drop or handle backpressure
        }

        buffer_[current_tail & (Capacity - 1)].chunk = item;
        tail_.store(current_tail + 1, std::memory_order_release);
        return true;
    }

    bool pop(TelemetryChunk& item) {
        const size_t current_head = head_.load(std::memory_order_relaxed);
        const size_t current_tail = tail_.load(std::memory_order_acquire);

        if (current_head == current_tail) {
            return false; // Buffer empty
        }

        item = buffer_[current_head & (Capacity - 1)].chunk;
        head_.store(current_head + 1, std::memory_order_release);
        return true;
    }

    [[nodiscard]] size_t size() const noexcept {
        size_t head = head_.load(std::memory_order_acquire);
        size_t tail = tail_.load(std::memory_order_acquire);
        return tail >= head ? tail - head : 0;
    }
};