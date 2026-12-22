#include <bits/stdc++.h>
using namespace std;
using ll = long long;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n, m, s, t;
    cin >> n >> m >> s >> t;
    vector<vector<pair<int, int>>> g(n);
    while (m--) {
        int a, b, w;
        cin >> a >> b >> w;
        g[a].emplace_back(b, w);
    }
    vector<ll> d(n, -1);
    vector<int> prev(n, -1);
    using Item = pair<ll, int>;
    priority_queue<Item, vector<Item>, greater<>> q;
    d[s] = 0;
    q.emplace(0, s);
    while (!q.empty()) {
        auto [du, u] = q.top();
        q.pop();
        if (du != d[u]) continue;
        if (u == t) break;
        for (auto [v, w] : g[u]) {
            ll cand = du + w;
            if (d[v] < 0 || cand < d[v]) {
                d[v] = cand;
                prev[v] = u;
                q.emplace(cand, v);
            }
        }
    }
    if (d[t] == -1) {
        cout << -1 << '\n';
    } else {
        vector<int> path;
        for (int x = t; x != s; x = prev[x]) path.push_back(x);
        cout << d[t] << ' ' << path.size() << '\n';
        for (int v : views::reverse(path)) cout << prev[v] << ' ' << v << '\n';
    }
}
