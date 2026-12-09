#include <boost/beast/core.hpp>
#include <boost/beast/websocket.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <hiredis/hiredis.h>
#include <iostream>
#include <string>
#include <thread>
#include <chrono>
#include <vector>
#include <mutex>
#include <cmath>

namespace beast = boost::beast;
namespace websocket = beast::websocket;
namespace net = boost::asio;
using tcp = net::ip::tcp;

// Thread-safe client manager for broadcasting
std::mutex g_clients_mutex;
std::vector<std::shared_ptr<websocket::stream<tcp::socket>>> g_clients;

// Redis Ring-Buffer connection helper
redisContext* init_redis() {
    redisContext* c = redisConnect("127.0.0.1", 6379);
    if (c == NULL || c->err) {
        if (c) {
            std::cerr << "Redis Error: " << c->errstr << std::endl;
            redisFree(c);
        } else {
            std::cerr << "Redis connection error: can't allocate context" << std::endl;
        }
        return nullptr;
    }
    std::cout << "[KenJoe OS] Connected to Redis Ring-Buffer Store" << std::endl;
    return c;
}

void broadcast_telemetry_loop() {
    redisContext* redis = init_redis();
    double time_counter = 0.0;

    while (true) {
        // Generate live vehicle physics telemetry
        double speed = 120.0 + 80.0 * std::sin(time_counter * 0.5);
        double rpm = 2500.0 + 5500.0 * std::abs(std::sin(time_counter * 0.5));
        double g_force = 0.8 * std::cos(time_counter);

        std::string json_payload = "{\"speed\":" + std::to_string(speed) + 
                                   ",\"rpm\":" + std::to_string(rpm) + 
                                   ",\"gForce\":" + std::to_string(g_force) + "}";

        // Push to Redis Stream ring-buffer (capped to last 1000 entries)
        if (redis) {
            redisCommand(redis, "XADD kenjoe:telemetry MAXLEN ~ 1000 * speed %s rpm %s gforce %s",
                         std::to_string(speed).c_str(),
                         std::to_string(rpm).c_str(),
                         std::to_string(g_force).c_str());
        }

        // Broadcast to all active WebGL client sockets
        {
            std::lock_guard<std::mutex> lock(g_clients_mutex);
            for (auto it = g_clients.begin(); it != g_clients.end(); ) {
                try {
                    (*it)->write(net::buffer(json_payload));
                    ++it;
                } catch (...) {
                    it = g_clients.erase(it); // Remove disconnected clients
                }
            }
        }

        time_counter += 0.033;
        std::this_thread::sleep_for(std::chrono::milliseconds(33)); // ~30Hz
    }

    if (redis) redisFree(redis);
}

void handle_client(tcp::socket socket) {
    auto ws = std::make_shared<websocket::stream<tcp::socket>>(std::move(socket));
    try {
        ws->accept();
        {
            std::lock_guard<std::mutex> lock(g_clients_mutex);
            g_clients.push_back(ws);
        }
        std::cout << "[KenJoe OS] Client connected. Total active: " << g_clients.size() << std::endl;

        // Keep session alive
        for(;;) {
            beast::flat_buffer buffer;
            ws->read(buffer);
        }
    } catch (...) {
        std::lock_guard<std::mutex> lock(g_clients_mutex);
        g_clients.erase(std::remove(g_clients.begin(), g_clients.end(), ws), g_clients.end());
        std::cout << "[KenJoe OS] Client disconnected." << std::endl;
    }
}

int main() {
    try {
        net::io_context ioc{1};
        tcp::acceptor acceptor{ioc, {tcp::v4(), 9001}};
        std::cout << "KenJoe OS Multi-Client Telemetry Server active on port 9001" << std::endl;

        // Launch background telemetry broadcast & Redis logging thread
        std::thread(broadcast_telemetry_loop).detach();

        while (true) {
            tcp::socket socket{ioc};
            acceptor.accept(socket);
            std::thread(handle_client, std::move(socket)).detach();
        }
    } catch (std::exception const& e) {
        std::cerr << "Server Error: " << e.what() << std::endl;
        return EXIT_FAILURE;
    }
}