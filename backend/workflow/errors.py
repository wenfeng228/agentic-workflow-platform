class Denied(Exception):
    def __init__(self, code, *, passed=0):
        self.passed = passed
        super().__init__(code)
        self.code = code
