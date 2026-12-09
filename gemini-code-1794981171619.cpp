#include <boost/beast/core.hpp>
#include <boost/beast/websocket.hpp>
#include <boost/asio/ip/tcp.hpp>
#include <iostream>
#include <string>
#include <thread>
#include <chrono>
#include <cmath>

namespace beast = boost::beast;
namespace http = beast::http;
namespace websocket = beast::websocket;
namespace net = boost::asio;
using tcp = net::ip::tcp;

// Simulate vehicle telemetry loop
void telemetry_session(websocket::stream<tcp::socket>& ws) {
    try {
        ws.accept();
        double time_counter = 0.0;

        while (true) {
            // Generate live simulation metrics (Speed, RPM, G-Force)
            double speed = 120.0 + 80.0 * std::sin(time_counter * 0.5);
            double rpm = 2500.0 + 5500.0 * std::abs(std::sin(time_counter * 0.5));
            double g_force = 0.8 * std::cos(time_counter);

            // Construct JSON payload matching KenJoe OS schema
            std::string json_payload = "{\"speed\":" + std::to_string(speed) + 
                                       ",\"rpm\":" + std::to_string(rpm) + 
                                       ",\"gForce\":" + std::to_string(g_force) + "}";

            ws.write(net::buffer(json_payload));

            time_counter += 0.033; // ~30Hz tick rate
            std::this_thread::sleep_for(std::chrono::milliseconds(33));
        }
    } catch (beast::system_error const& se) {
        if(se.code() != websocket::error::closed)
            std::cerr << "Telemetry error: " << se.code().message() << std::endl;
    }
}

int main() {
    try {
        net::io_context ioc{1};
        tcp::acceptor acceptor{ioc, {tcp::v4(), 9001}};
        std::cout << "KenJoe OS C++ Telemetry Server active on ws://localhost:9001" << std::endl;

        while (true) {
            tcp::socket socket{ioc};
            acceptor.accept(socket);
            std::thread{telemetry_session, websocket::stream<tcp::socket>{std::move(socket)}}.detach();
        }
    } catch (std::exception const& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return EXIT_FAILURE;
    }
}