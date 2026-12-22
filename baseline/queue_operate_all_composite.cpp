#include <bits/stdc++.h>
using namespace std;
using ll = long long;
constexpr int P = 998244353;
struct Map { int a, b; };
Map join(Map l, Map r) {
    return {int(ll(r.a)*l.a%P), int((ll(r.a)*l.b+r.b)%P)};
}
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int q;
    cin >> q;
    Map unit{1, 0}, suffix = unit;
    vector<Map> front{unit}, back;
    while (q--) {
        int op;
        cin >> op;
        if (op == 0) {
            Map f;
            cin >> f.a >> f.b;
            back.push_back(f);
            suffix = join(suffix, f);
        } else if (op == 1) {
            if (front.size() == 1) {
                while (!back.empty()) {
                    front.push_back(join(back.back(), front.back()));
                    back.pop_back();
                }
                suffix = unit;
            }
            front.pop_back();
        } else {
            int x;
            cin >> x;
            Map all = join(front.back(), suffix);
            cout << (ll(all.a)*x+all.b)%P << '\n';
        }
    }
}
