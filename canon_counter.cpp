#include <algorithm>
#include <chrono>
#include <iostream>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

using namespace std;

const int INF = 1e9;

struct Config {
    int N;
    int K;
    vector<vector<int>> avoidance;
    chrono::steady_clock::time_point deadline;
};

struct Information {
    vector<vector<pair<int, int>>> linked_list;
    vector<int> sigma_prev;
    vector<int> sigma_next;

    Information(int N, int K) {
        linked_list.resize(N + 1, vector<pair<int, int>>(K + 1, {-1, -1}));
        linked_list[0][0] = {1, 1};
        for (int j = 1; j < K; j++) {
            linked_list[1][j] = {1, j + 1};
        }
        linked_list[1][K] = {0, 0};

        sigma_prev.resize(N + 1, -1);
        sigma_next.resize(N + 1, -1);
        sigma_prev[0] = 1;
        sigma_prev[1] = 0;
        sigma_next[0] = 1;
        sigma_next[1] = 0;
    }
};

struct SearchState {
    long long count = 0;
    long long nodes = 0;
    bool timed_out = false;
};

bool has_avoidance(const Config& cfg, const Information& info, int number) {
    for (const auto& pattern : cfg.avoidance) {
        int max_number = *max_element(pattern.begin(), pattern.end());
        if (max_number > number) continue;

        vector<int> numbers;
        numbers.reserve(number - 1);
        for (int i = 0; i < number - max_number; i++) numbers.push_back(0);
        for (int i = 0; i < max_number - 1; i++) numbers.push_back(1);

        vector<int> convert_list;
        convert_list.reserve(max_number - 1);
        vector<int> converted_pattern(pattern.size());

        do {
            convert_list.clear();
            for (int i = 0; i < (int)numbers.size(); i++) {
                if (numbers[i] == 1) convert_list.push_back(i + 1);
            }
            for (int i = 0; i < (int)pattern.size(); i++) {
                converted_pattern[i] = (pattern[i] == max_number ? number : convert_list[pattern[i] - 1]);
            }

            int left = 0;
            pair<int, int> cur_pos = {0, 0};
            while (true) {
                cur_pos = info.linked_list[cur_pos.first][cur_pos.second];
                if (cur_pos.first == converted_pattern[left]) {
                    left++;
                    if (left == (int)converted_pattern.size()) return true;
                }
                if (cur_pos.first == 0 && cur_pos.second == 0) break;
            }
        } while (next_permutation(numbers.begin(), numbers.end()));
    }
    return false;
}

void rec(const Config& cfg, Information& info, SearchState& state, pair<int, int> x, pair<int, int> y) {
    if (state.timed_out) return;
    if ((++state.nodes & 4095) == 0) {
        if (chrono::steady_clock::now() >= cfg.deadline) {
            state.timed_out = true;
            return;
        }
    }

    int N = cfg.N;
    int K = cfg.K;
    int number = x.first;
    int copy = x.second;

    if (number > N) {
        if (N == 1 && has_avoidance(cfg, info, 1)) return;
        state.count++;
        return;
    }

    if (copy == 1) {
        pair<int, int> cur_pos = {0, 0};
        int prev_element = 0;
        int cnt = INF;

        while (true) {
            if (info.sigma_next[prev_element] == cur_pos.first) {
                prev_element = cur_pos.first;
                cnt = 1;
            } else if (prev_element == cur_pos.first) {
                cnt++;
            }

            info.linked_list[number][copy] = info.linked_list[cur_pos.first][cur_pos.second];
            info.linked_list[cur_pos.first][cur_pos.second] = {number, copy};

            info.sigma_prev[number] = prev_element;
            info.sigma_next[number] = info.sigma_next[prev_element];
            info.sigma_next[prev_element] = number;
            info.sigma_prev[info.sigma_next[number]] = number;

            // Early pruning: check avoidance on every copy placed
            if (!has_avoidance(cfg, info, number)) {
                rec(cfg, info, state, {(K == copy ? number + 1 : number), (K == copy ? 1 : copy + 1)}, {prev_element, cnt});
            }

            info.sigma_prev[info.sigma_next[number]] = prev_element;
            info.sigma_next[prev_element] = info.sigma_next[number];
            info.sigma_prev[number] = -1;
            info.sigma_next[number] = -1;

            info.linked_list[cur_pos.first][cur_pos.second] = info.linked_list[number][copy];
            info.linked_list[number][copy] = {-1, -1};

            if (state.timed_out) return;

            cur_pos = info.linked_list[cur_pos.first][cur_pos.second];
            if (cur_pos.first == 0 && cur_pos.second == 0) break;
        }
    } else {
        pair<int, int> lower = (y.second >= copy ? make_pair(x.first, x.second - 1) : make_pair(y.first, copy));
        pair<int, int> upper = (info.sigma_next[number] == 0 ? make_pair(0, 0) : make_pair(info.sigma_next[number], copy));
        pair<int, int> cur_pos = lower;
        pair<int, int> new_y = y;

        while (true) {
            if (cur_pos.first == y.first) {
                new_y.second = cur_pos.second;
            }

            info.linked_list[number][copy] = info.linked_list[cur_pos.first][cur_pos.second];
            info.linked_list[cur_pos.first][cur_pos.second] = {number, copy};

            if (!has_avoidance(cfg, info, number)) {
                rec(cfg, info, state, {(K == copy ? number + 1 : number), (K == copy ? 1 : copy + 1)}, new_y);
            }

            info.linked_list[cur_pos.first][cur_pos.second] = info.linked_list[number][copy];
            info.linked_list[number][copy] = {-1, -1};

            if (state.timed_out) return;

            cur_pos = info.linked_list[cur_pos.first][cur_pos.second];
            if (cur_pos == upper) break;
        }
    }
}

vector<int> parse_pattern(const string& s) {
    vector<int> pat;
    stringstream ss(s);
    string token;
    while (getline(ss, token, ',')) {
        if (!token.empty()) pat.push_back(stoi(token));
    }
    return pat;
}

int main(int argc, char* argv[]) {
    if (argc < 4) {
        cerr << "Usage: canon_counter <N> <K> <timeout_ms> [pat1 pat2 ...]\n";
        return 1;
    }

    Config cfg;
    cfg.N = stoi(argv[1]);
    cfg.K = stoi(argv[2]);
    long long timeout_ms = stoll(argv[3]);
    cfg.deadline = chrono::steady_clock::now() + chrono::milliseconds(timeout_ms);

    for (int i = 4; i < argc; i++) {
        cfg.avoidance.push_back(parse_pattern(argv[i]));
    }

    Information info(cfg.N, cfg.K);
    SearchState state;
    rec(cfg, info, state, {2, 1}, {-1, -1});

    if (state.timed_out) {
        cout << "TIMEOUT\n";
    } else {
        cout << state.count << "\n";
    }
    return 0;
}