// Output checker for the rehearsal problem D "Pair Sum".
//
//   checker <input file> <program output>
//
// Exit code 0: accepted.  Exit code 1: wrong answer (the reason is printed).
// Any valid pair is accepted; "-1" is accepted only if no pair exists, which
// the checker decides from the input itself.
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

[[noreturn]] static void wrong(const std::string& msg) {
    std::printf("%s\n", msg.c_str());
    std::exit(1);
}

static bool parse_index(const std::string& tok, long long& value) {
    if (tok.empty() || tok.size() > 18) return false;
    for (char c : tok)
        if (c < '0' || c > '9') return false;
    value = std::stoll(tok);
    return true;
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::fprintf(stderr, "usage: %s <input> <program output>\n", argv[0]);
        return 2;
    }
    std::ifstream in(argv[1]);
    long long n, s;
    if (!(in >> n >> s) || n < 2) {
        std::fprintf(stderr, "cannot read the input file\n");
        return 2;
    }
    std::vector<long long> a(n);
    for (auto& x : a) in >> x;

    std::vector<long long> sorted = a;
    std::sort(sorted.begin(), sorted.end());
    bool exists = false;
    for (std::size_t lo = 0, hi = sorted.size() - 1; lo < hi;) {
        long long sum = sorted[lo] + sorted[hi];
        if (sum == s) { exists = true; break; }
        if (sum < s) ++lo; else --hi;
    }

    std::ifstream out(argv[2]);
    std::vector<std::string> tokens;
    std::string tok;
    while (tokens.size() < 3 && out >> tok) tokens.push_back(tok.substr(0, 40));
    if (tokens.empty()) wrong("no output");
    if (tokens.size() == 1 && tokens[0] == "-1") {
        if (exists) wrong("printed -1, but there is a pair");
        std::printf("OK (no pair)\n");
        return 0;
    }
    if (tokens.size() != 2) wrong("expected two indices i j, or -1");
    long long i, j;
    if (!parse_index(tokens[0], i) || !parse_index(tokens[1], j))
        wrong("expected two indices i j, got '" + tokens[0] + " " + tokens[1] + "'");
    if (!(1 <= i && i < j && j <= n))
        wrong("indices must satisfy 1 <= i < j <= n, got " + tokens[0] + " " + tokens[1]);
    if (a[i - 1] + a[j - 1] != s)
        wrong("a_i + a_j = " + std::to_string(a[i - 1] + a[j - 1]) + " != s = " + std::to_string(s));
    std::printf("OK\n");
    return 0;
}
