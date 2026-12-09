#include <atomic>
#include <vector>
#include <memory>
#include <optional>
#include <new>
#include <span>

template <typename T, size_t Capacity>
requires (Capacity > 0 && (Capacity & (Capacity - 1)) == 0) // Enforce power-of-two capacity
class LockFreeRingBuffer {
private:
    static constexpr size_t kMask = Capacity - 1;
    
    // Align head and tail on separate cache lines to prevent false sharing
    alignas(std::hardware_destructive_interference_size) std::atomic<size_t> head_{0};
    alignas(std::hardware_destructive_interference_size) std::atomic<size_t> tail_{0};
    
    // Underlying storage for fixed-size buffer
    std::unique_ptr<T[]> buffer_;

public:
    LockFreeRingBuffer() : buffer_(std::make_unique<T[]>(Capacity)) {}

    ~LockFreeRingBuffer() = default;

    // Non-copyable, non-movable for safety in real-time telemetry pipelines
    LockFreeRingBuffer(const LockFreeRingBuffer&) = delete;
    LockFreeRingBuffer& operator=(const LockFreeRingBuffer&) = delete;

    bool push(const T& item) {
        size_t current_head = head_.load(std::memory_order_relaxed);
        size_t current_tail = tail_.load(std::memory_order_acquire);

        if (current_head - current_tail >= Capacity) {
            return false; // Buffer full; drop or handle backpressure in telemetry stream
        }

        buffer_[current_head & kMask] = item;
        head_.store(current_head + 1, std::memory_order_release);
        return true;
    }

    bool push(T&& item) {
        size_t current_head = head_.load(std::memory_order_relaxed);
        size_t current_tail = tail_.load(std::memory_order_acquire);

        if (current_head - current_tail >= Capacity) {
            return false;
        }

        buffer_[current_head & kMask] = std::move(item);
        head_.store(current_head + 1, std::memory_order_release);
        return true;
    }

    std::optional<T> pop() {
        size_t current_tail = tail_.load(std::memory_order_relaxed);
        size_t current_head = head_.load(std::memory_order_acquire);

        if (current_tail == current_head) {
            return std::nullopt; // Buffer empty
        }

        T item = std::move(buffer_[current_tail & kMask]);
        tail_.store(current_tail + 1, std::memory_order_release);
        return item;
    }

    [[nodiscard]] size_t approximate_size() const noexcept {
        size_t h = head_.load(std::memory_order_relaxed);
        size_t t = tail_.load(std::memory_order_relaxed);
        return (h >= t) ? (h - t) : 0;
    }
};