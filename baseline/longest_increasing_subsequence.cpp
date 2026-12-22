#include <bits/stdc++.h>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<int> a(n), tails, rank(n);
    for (int& x : a) cin >> x;
    for (int i = 0; i < n; ++i) {
        int k = lower_bound(tails.begin(), tails.end(), a[i]) - tails.begin();
        rank[i] = k;
        if (k == int(tails.size())) tails.push_back(a[i]);
        else tails[k] = a[i];
    }
    vector<int> ans;
    int want = int(tails.size()) - 1;
    for (int i = n-1; i >= 0; --i)
        if (rank[i] == want) {
            ans.push_back(i);
            --want;
        }
    reverse(ans.begin(), ans.end());
    cout << ans.size() << '\n';
    for (int i = 0; i < int(ans.size()); ++i)
        cout << ans[i] << (i+1 == int(ans.size()) ? '\n' : ' ');
}
