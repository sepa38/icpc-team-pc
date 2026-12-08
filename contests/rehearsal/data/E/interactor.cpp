// Interactor for the rehearsal problem E "Treasure Hunt"
// (DOMjudge interactive validator interface):
//
//   interactor <input file> <answer file> <feedback dir>  < program output  > program input
//
// Exit code 42: accepted, 43: wrong answer; the reason is written to
// <feedback dir>/judgemessage.txt.  The input file contains "n t".
#include <cctype>
#include <cstdio>
#include <cstdlib>
#include <string>

static const int MAX_DIGS = 30;
static const std::size_t MAX_LINE = 100;
static std::string feedback_dir;

[[noreturn]] static void verdict(int code, const std::string& msg) {
    std::string path = feedback_dir + "/judgemessage.txt";
    if (FILE* f = std::fopen(path.c_str(), "a")) {
        std::fprintf(f, "%s\n", msg.c_str());
        std::fclose(f);
    }
    std::exit(code);
}
[[noreturn]] static void accept(const std::string& msg) { verdict(42, msg); }
[[noreturn]] static void reject(const std::string& msg) { verdict(43, msg); }

// Reads one line from the program (without the newline).  Returns false at EOF.
static bool read_line(std::string& line) {
    line.clear();
    int c;
    while ((c = std::getchar()) != EOF && c != '\n') {
        if (line.size() >= MAX_LINE) reject("line too long: '" + line.substr(0, 30) + "...'");
        line += static_cast<char>(c);
    }
    return c != EOF || !line.empty();
}

static void send(const char* msg) {
    if (std::printf("%s\n", msg) < 0 || std::fflush(stdout) != 0)
        reject("the program terminated before finding the treasure");
}

int main(int argc, char** argv) {
    if (argc < 4) {
        std::fprintf(stderr, "usage: %s <input> <answer> <feedback dir>\n", argv[0]);
        return 2;
    }
    feedback_dir = argv[3];
    long long n, t;
    FILE* in = std::fopen(argv[1], "r");
    if (!in || std::fscanf(in, "%lld %lld", &n, &t) != 2 || !(1 <= t && t <= n)) {
        std::fprintf(stderr, "bad input file\n");
        return 2;
    }
    std::fclose(in);

    send(std::to_string(n).c_str());
    std::string line;
    for (int dig = 1;; ++dig) {
        if (!read_line(line))
            reject("the program terminated after " + std::to_string(dig - 1) + " digs without finding the treasure");
        std::size_t b = 0, e = line.size();
        while (b < e && std::isspace(static_cast<unsigned char>(line[b]))) ++b;
        while (e > b && std::isspace(static_cast<unsigned char>(line[e - 1]))) --e;
        std::string tok = line.substr(b, e - b);
        bool digits = !tok.empty() && tok.size() <= 10;
        for (char c : tok) digits = digits && std::isdigit(static_cast<unsigned char>(c));
        if (!digits) reject("dig " + std::to_string(dig) + ": expected a position, got '" + tok.substr(0, 30) + "'");
        long long x = std::stoll(tok);
        if (x < 1 || x > n)
            reject("dig " + std::to_string(dig) + ": position " + tok + " is out of range [1, " + std::to_string(n) + "]");
        if (x == t) {
            send("found");
            std::fclose(stdout);    // the program reads EOF if it tries to continue
            int c;
            while ((c = std::getchar()) != EOF)
                if (!std::isspace(c)) reject("extra output after the treasure was found");
            accept("found the treasure at " + std::to_string(t) + " in " + std::to_string(dig) + " digs");
        }
        if (dig == MAX_DIGS) reject("the treasure was not found in " + std::to_string(MAX_DIGS) + " digs");
        send(t < x ? "left" : "right");
    }
}
