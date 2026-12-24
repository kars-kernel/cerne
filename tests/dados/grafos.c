int externa(int);

int sequencia(int a, int b) { return externa(a) + externa(b); }

int se(int a) {
    if (a > 10) a = externa(a);
    return a + 1;
}

int laco(const int *v, int n) {
    int s = 0;
    for (int i = 0; i < n; i++) s += v[i];
    return s;
}

int escolha(int x) {
    switch (x) {
        case 0: return externa(7);
        case 1: return x + externa(1);
        case 2: return externa(2) * 3;
        case 3: return externa(3) - 9;
        case 4: return externa(4) ^ 5;
        default: return 0;
    }
}

int fatorial(int n) { return n <= 1 ? 1 : n * fatorial(n - 1); }
