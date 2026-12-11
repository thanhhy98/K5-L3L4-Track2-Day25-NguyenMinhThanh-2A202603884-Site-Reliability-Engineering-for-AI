# Báo cáo Day 25: SRE cho dịch vụ LLM

Họ tên: Nguyễn Minh Thành · MSSV: 2A202603884 · Máy đo (CPU, số lõi, OS, Python): Intel Core i5-5350U, 2 physical cores, 4 logical CPUs, Ubuntu 26.04.1 LTS, Python 3.12.16.

Mọi số liệu dẫn kèm đường dẫn tệp trong `results/`.


## Phần A: SLI, SLO và baseline

### A1. SLI đã chọn và lý do tách TTFT/TPOT

SLI được lựa chọn:

- Availability SLI: tỷ lệ request trả về HTTP 200 trên tổng số request.
- Latency SLI: tỷ lệ request thành công có TTFT không vượt quá 800 ms, theo dõi thêm p95 TTFT.
- TPOT: thời gian trung bình để sinh mỗi token sau token đầu tiên.
- Good rate: tỷ lệ request vừa thành công vừa có TTFT không vượt quá 800 ms trên tổng số request.

SLO của hệ thống:

- Availability >= 99% trong cửa sổ 30 ngày.
- TTFT p95 <= 800 ms.

SLI là chỉ số đo lường thực tế, SLO là mục tiêu
cần đạt, còn SLA là cam kết dịch vụ với khách hàng,
có thể đi kèm chế tài khi vi phạm.

Cần tách TTFT và TPOT vì hai chỉ số phản ánh
hai khía cạnh khác nhau của trải nghiệm streaming:

- TTFT đo thời gian người dùng chờ token đầu tiên,
  bao gồm xử lý request, hàng đợi và prefill.
- TPOT đo tốc độ sinh token sau token đầu tiên,
  chủ yếu phụ thuộc vào quá trình decode.

Nếu chỉ đo tổng latency, độ dài câu trả lời có thể
che khuất thời gian chờ ban đầu hoặc tốc độ sinh token.

#### Kết quả baseline

Nguồn: `results/before/final-run/baseline.json`.

Kịch bản: tenant shop, tải 8 request/s trong 15 giây,
không chủ động tiêm lỗi, seed = 25.

| Metric | Kết quả | Mục tiêu |
|---|---:|---:|
| Tổng request | 137 | - |
| HTTP 200 | 137 | - |
| Request lỗi | 0 | - |
| Availability | 100% | >= 99% |
| Good rate | 100% | - |
| TTFT p50 | 124.6 ms | - |
| TTFT p95 | 175.2 ms | <= 800 ms |
| TTFT p99 | 262.9 ms | - |
| TPOT p50 | 8.30 ms | - |
| TPOT p95 | 8.52 ms | - |
| Fallback share | 0% | - |
| Mean attempts | 1.0 | - |

Baseline đạt cả hai ngưỡng SLO trong lần đo.
TTFT p95 thấp hơn ngưỡng 624.8 ms, tương đương
thấp hơn 78.1% so với giới hạn cho phép.

Tuy nhiên, kết quả đo ngắn trong điều kiện bình thường
chưa đủ để khẳng định hệ thống đạt SLO trong 30 ngày
hoặc khi xảy ra lỗi provider và quá tải.

### A2. Tự tính p95 TTFT

Nguồn: `results/before/final-run/baseline.requests.jsonl`.

Tính lại percentile theo đúng phương pháp
được sử dụng trong `vlab/gateway.py`:

```python
import json
from pathlib import Path

rows = [
    json.loads(line)
    for line in Path(
        "results/before/final-run/baseline.requests.jsonl"
    ).read_text().splitlines()
]

ttft = sorted(
    r["ttft_ms"] for r in rows
    if r["status"] == 200
    and r["ttft_ms"] is not None
)

p95 = ttft[min(len(ttft) - 1, int(0.95 * len(ttft)))]
print(p95)
```

Với 137 request thành công:

- Index = int(0.95 * 137) = 130.
- Lấy phần tử thứ 131 trong mảng đã sắp xếp.
- Giá trị p95 trong baseline.json: 175.2 ms.
- Kết quả tính lại: 175.2 ms.
- Sai lệch so với results/before/final-run/baseline.json: 0 ms.

Nếu sử dụng phương pháp percentile nội suy,
kết quả có thể khác do cách xác định percentile.

#### Kiểm tra log và span

Nguồn:

- `results/before/final-run/baseline.requests.jsonl`
- `results/before/final-run/baseline.spans.jsonl`

Ví dụ request có correlation_id `000001-608099f6`:

| Thuộc tính | Giá trị |
|---|---|
| Tenant | shop |
| Model | main-large |
| HTTP status | 200 |
| Attempts | 1 |
| TTFT | 152.6 ms |
| TPOT | 8.36 ms |
| Total latency | 412.1 ms |
| Input tokens | 72 |
| Output tokens | 32 |
| Fallback | false |

Span tương ứng có trace_id trùng với correlation_id,
status OK và duration_ms = 412.1.

Các thuộc tính GenAI trong span cho phép quan sát
model, provider, số token sử dụng và trạng thái HTTP,
hỗ trợ truy vết và phân tích sự cố.

### A3. Error budget trong 30 ngày

Với availability SLO = 99%:

- Error budget = 1 - 0.99 = 0.01 = 1%.
- Tổng thời gian = 30 * 24 * 60 = 43,200 phút.
- Error budget quy đổi theo thời gian:

  43,200 * 0.01 = 432 phút = 7 giờ 12 phút.

Giả sử lưu lượng không đổi ở mức 300 request/phút:

- Tổng request = 43,200 * 300 = 12,960,000.
- Số request lỗi được phép:

  12,960,000 * 0.01 = 129,600 request.

Như vậy, error budget trong 30 ngày tương đương
432 phút gián đoạn hoàn toàn ở lưu lượng không đổi,
hoặc 129,600 request lỗi.

Đây là SLO dựa trên request nên khi lưu lượng thay đổi,
error budget thực tế cần được tính theo số request lỗi,
không chỉ dựa trên thời gian downtime.

### Quyết định cấu hình SLO

Giữ nguyên `submission/slo.json`:

- ttft_p95_ms: 800
- availability: 0.99
- window_days: 30

Không nới lỏng SLO để phù hợp với kết quả đo.
Baseline hiện tại đạt yêu cầu và được giữ làm mốc
so sánh khi thử nghiệm resilience, fairness và capacity
ở các checkpoint tiếp theo.




## Phần B: Resilience dưới chaos

### B1. So sánh kết quả trước và sau khi cải tiến policy

#### Cấu hình policy

- `max_attempts = 2`: giới hạn số lần gọi trên mỗi model.
- `fallback_model = "fallback-small"`.
- Exponential backoff: base = 50 ms, cap = 250 ms.
- Full jitter để phân tán thời điểm retry.
- Tôn trọng Retry-After do provider trả về.
- Circuit breaker mở sau 5 lỗi liên tiếp.
- Thời gian reset circuit breaker: 2 giây.
- Giữ nguyên token bucket và load shedding để đánh giá
  riêng tác động của resilience trong CP2.

#### Kết quả thực nghiệm

Nguồn:
- `results/before/chaos.json`
- `results/before/final-run/chaos.json`

| Scenario | Policy | Success rate | Good rate | p95 TTFT (ms) | Amplification | Fallback share |
|---|---|---:|---:|---:|---:|---:|
| errors | Before | 76.81% | 76.81% | 154.1 | 1.000x | 0.00% |
| errors | After | 100.00% | 100.00% | 157.7 | 1.290x | 7.25% |
| outage | Before | 0.00% | 0.00% | N/A | 1.000x | 0.00% |
| outage | After | 100.00% | 100.00% | 91.3 | 1.203x | 100.00% |
| ratelimit | Before | 85.19% | 85.19% | 172.6 | 1.000x | 0.00% |
| ratelimit | After | 90.12% | 81.48% | 1117.7 | 1.333x | 2.74% |

Amplification = provider_calls / client_requests.

#### Phân tích từng kịch bản

**Errors:**

- Success rate tăng 23.19 điểm phần trăm,
  từ 76.81% lên 100%.
- Good rate đạt 100%.
- p95 TTFT chỉ tăng 3.6 ms, từ 154.1 lên 157.7 ms,
  vẫn thấp hơn đáng kể so với SLO 800 ms.
- Amplification đạt 1.290x, thấp hơn giới hạn 1.6x.
- Fallback share đạt 7.25%.

Retry và fallback giúp phục hồi các request gặp lỗi
503 tạm thời với chi phí độ trễ tương đối nhỏ.

**Outage:**

- Success rate tăng từ 0% lên 100%.
- Good rate đạt 100%.
- p95 TTFT đạt 91.3 ms.
- Amplification đạt 1.203x.
- Fallback share đạt 100%.

Khi main-large ngừng hoạt động, circuit breaker
hạn chế các cuộc gọi tới model đang lỗi.
Fallback-small tiếp tục phục vụ toàn bộ request.

p95 TTFT thấp do fallback-small là model nhẹ hơn
và có tốc độ xử lý nhanh hơn trong môi trường lab.

Tuy nhiên, availability cao không đảm bảo chất lượng
câu trả lời tương đương primary model. Chất lượng
nội dung chưa được đánh giá trong benchmark này.

**Ratelimit:**

- Success rate tăng từ 85.19% lên 90.12%.
- Good rate giảm từ 85.19% xuống 81.48%.
- p95 TTFT tăng lên 1117.7 ms, vượt SLO 800 ms.
- Amplification tăng từ 1.000x lên 1.333x.
- Fallback share đạt 2.74%.

Retry cải thiện availability nhưng làm tăng latency
và số cuộc gọi tới provider khi tài nguyên đã bị
giới hạn. Trade-off được phân tích tại mục B3.


#### Đo lường theo từng hook (Ablation experiment)

Để đánh giá đóng góp của từng cơ chế resilience,
thực hiện ablation experiment với 5 phiên bản policy.

Mỗi phiên bản kế thừa phiên bản trước và bổ sung
một nhóm thay đổi. Các phiên bản được kiểm tra
trên cùng cấu hình kịch bản chaos.

Nguồn kết quả: `results/ablation/`.

#### Cấu hình từng phiên bản

| Stage | Retry | Backoff + jitter | Breaker | Fallback |
|---|---|---|---|---|
| 00-starter | Không | Không | Không | Không |
| 01-retry | Có | Không | Không | Không |
| 02-backoff | Có | Có | Không | Không |
| 03-breaker | Có | Có | Có | Không |
| 04-fallback | Có | Có | Có | Có |

Stage 01 bổ sung đồng thời is_retryable và
max_attempts = 2 vì hai thay đổi này cần thiết
để kích hoạt cơ chế retry.

Stage 02 bổ sung exponential backoff, full jitter
và xử lý Retry-After.

#### Kiểm tra tính độc lập của policy

| Stage | SHA256 prefix |
|---|---|
| 00-starter | 76e6e8fd89452247c |
| 01-retry | 3e38066223434a4b |
| 02-backoff | 16662502b7fdfb57 |
| 03-breaker | 0788e74b332f7065 |
| 04-fallback | 13e12e7291aaf3f3 |

Kết quả: 5/5 policy hash khác nhau.

Mỗi thư mục kết quả lưu policy.py, policy.sha256
và chaos.json tương ứng.

Stage 00 tái tạo hành vi của starter policy,
không nhất thiết giống từng byte với file
starter ban đầu.

Sau khi hoàn tất thực nghiệm, script khôi phục
policy CP2 đầy đủ.

#### Kết quả kịch bản errors

| Stage | Success rate | Good rate | p95 TTFT (ms) | Amplification |
|---|---:|---:|---:|---:|
| 00-starter | 76.81% | 76.81% | 154.3 | 1.000x |
| 01-retry | 92.75% | 92.75% | 176.6 | 1.217x |
| 02-backoff | 94.20% | 94.20% | 192.4 | 1.232x |
| 03-breaker | 94.20% | 94.20% | 201.8 | 1.232x |
| 04-fallback | 100.00% | 100.00% | 156.3 | 1.290x |

Nhận xét:

- Retry cải thiện success rate từ 76.81% lên
  92.75%, tăng 15.94 điểm phần trăm.
- Backoff và full jitter tiếp tục cải thiện
  success rate lên 94.20% trong lần đo này.
- Circuit breaker không làm thay đổi success
  rate hoặc amplification trong kịch bản errors.
- Fallback phục hồi các request còn thất bại,
  đưa success rate lên 100%.
- Policy cuối cùng đạt p95 TTFT 156.3 ms,
  thấp hơn SLO 800 ms.
- Amplification cuối cùng đạt 1.290x,
  thấp hơn giới hạn 1.6x.

#### Kết quả kịch bản outage

| Stage | Success rate | Good rate | p95 TTFT (ms) | Amplification |
|---|---:|---:|---:|---:|
| 00-starter | 0.00% | 0.00% | N/A | 1.000x |
| 01-retry | 0.00% | 0.00% | N/A | 2.000x |
| 02-backoff | 0.00% | 0.00% | N/A | 2.000x |
| 03-breaker | 0.00% | 0.00% | N/A | 0.203x |
| 04-fallback | 100.00% | 100.00% | 91.2 | 1.203x |

Nhận xét:

- Retry không thể phục hồi request khi primary
  model ngừng hoạt động hoàn toàn.
- Retry làm amplification tăng từ 1.000x
  lên 2.000x mà không cải thiện availability.
- Backoff chỉ giãn thời điểm retry, không thể
  khắc phục sự cố outage kéo dài.
- Circuit breaker giảm amplification từ
  2.000x xuống 0.203x, tương đương giảm 89.85%
  số provider calls trung bình trên mỗi request.
- Circuit breaker bảo vệ provider nhưng không
  tự phục hồi availability.
- Fallback đưa success rate từ 0% lên 100%
  với amplification 1.203x.
- Policy cuối cùng đáp ứng cả ngưỡng success
  rate và amplification của CP2.

Kết quả cho thấy circuit breaker và fallback
có vai trò bổ trợ cho nhau: breaker giảm các
cuộc gọi vô ích, còn fallback duy trì dịch vụ.

#### Kết quả kịch bản ratelimit

| Stage | Success rate | Good rate | p95 TTFT (ms) | Amplification |
|---|---:|---:|---:|---:|
| 00-starter | 85.19% | 85.19% | 175.3 | 1.000x |
| 01-retry | 85.19% | 85.19% | 172.8 | 1.148x |
| 02-backoff | 88.89% | 82.72% | 1089.7 | 1.173x |
| 03-breaker | 88.89% | 82.72% | 1091.9 | 1.173x |
| 04-fallback | 90.12% | 81.48% | 1118.0 | 1.333x |

Nhận xét:

- Retry tức thời không cải thiện success rate,
  nhưng làm amplification tăng lên 1.148x.
- Backoff kết hợp Retry-After cải thiện
  success rate từ 85.19% lên 88.89%.
- Tuy nhiên, p95 TTFT tăng từ 172.8 ms
  lên 1089.7 ms, vượt SLO 800 ms.
- Circuit breaker không tạo ra cải thiện
  đáng kể trong kịch bản ratelimit.
- Fallback tiếp tục tăng success rate lên
  90.12%, nhưng good rate giảm còn 81.48%.

Retry-After giúp phục hồi request nhưng tạo
thêm thời gian chờ. Các model dùng chung quota
provider nên fallback không loại bỏ hoàn toàn
rate limit.

#### Tổng kết ablation experiment

| Cơ chế | Tác động quan sát được |
|---|---|
| Retry | Phục hồi lỗi tạm thời nhưng tăng tải |
| Backoff + jitter | Giãn retry, tôn trọng Retry-After |
| Circuit breaker | Hạn chế gọi provider đang lỗi |
| Fallback | Duy trì availability khi primary lỗi |

Policy cuối cùng đạt:

| Tiêu chí | Mục tiêu | Ablation stage 04 | Kết quả |
|---|---:|---:|---|
| Errors success rate | >= 97% | 100% | PASS |
| Outage success rate | >= 97% | 100% | PASS |
| Errors amplification | <= 1.6x | 1.290x | PASS |
| Outage amplification | <= 1.6x | 1.203x | PASS |

Ablation experiment xác nhận các cơ chế
resilience có chức năng bổ trợ lẫn nhau.

Retry phù hợp với lỗi tạm thời, nhưng không
phù hợp để tự xử lý outage kéo dài.

Circuit breaker giảm load amplification,
trong khi fallback duy trì availability.

Giới hạn thực nghiệm: mỗi phiên bản được đo
một lần trên mỗi kịch bản. Các biến động nhỏ
về latency có thể đến từ scheduling và tải
máy. Chưa có đủ số lần lặp để đánh giá
ý nghĩa thống kê của các khác biệt nhỏ.

Số liệu ablation được lưu riêng với benchmark
before/after ban đầu. Không ghi đè số liệu
đã sử dụng trong B3.


#### Kiểm tra tiêu chí CP2

| Tiêu chí | Mục tiêu | Thực tế | Kết quả |
|---|---:|---:|---|
| Errors success rate | >= 97% | 100% | PASS |
| Outage success rate | >= 97% | 100% | PASS |
| Errors amplification | <= 1.6x | 1.290x | PASS |
| Outage amplification | <= 1.6x | 1.203x | PASS |

Kết luận: Policy đáp ứng 4/4 tiêu chí định lượng
của CP2.

### B2. Chính sách retry, circuit breaker và fallback

#### Phân loại HTTP status

| HTTP status | Retry | Lý do |
|---|---|---|
| 400 | Không | Request không hợp lệ |
| 401 | Không | Lỗi xác thực |
| 403 | Không | Không đủ quyền |
| 404 | Không | Tài nguyên không tồn tại |
| 408 | Có | Timeout tạm thời |
| 429 | Có | Rate limit, cần tôn trọng Retry-After |
| 500 | Có | Lỗi server có thể mang tính tạm thời |
| 502 | Có | Lỗi upstream |
| 503 | Có | Provider quá tải hoặc gián đoạn |
| 504 | Có | Gateway timeout |

Retry các lỗi 400, 401, 403 hoặc 404 không giải quyết
nguyên nhân gốc và có thể làm tăng chi phí,
độ trễ và tải trên hệ thống.

Các lỗi tạm thời được retry với exponential backoff
kết hợp full jitter:

    upper = min(cap, base * 2 ** (attempt - 1))
    delay = random.uniform(0, upper)

Nếu provider cung cấp Retry-After:

    delay = max(delay, retry_after_s)

Full jitter giúp tránh việc nhiều request retry
đồng thời, hạn chế retry storm và tải đột biến.

Giới hạn max_attempts = 2 giúp kiểm soát
load amplification.

#### Circuit breaker

Circuit breaker có ba trạng thái:

- CLOSED: cho phép request đi qua bình thường.
  Sau 5 lỗi liên tiếp, chuyển sang OPEN.
- OPEN: từ chối các cuộc gọi mới tới model đang lỗi.
  Sau 2 giây, cho phép chuyển sang HALF-OPEN.
- HALF-OPEN: cho phép một request thăm dò.
  Nếu thành công, chuyển về CLOSED.
  Nếu thất bại, chuyển lại OPEN.

Sử dụng threading.Lock để bảo vệ trạng thái
circuit breaker khi có nhiều request đồng thời.

Một giới hạn của gateway hiện tại là các request
đã được chấp nhận trước khi breaker mở vẫn có thể
tiếp tục retry. Điều này giải thích vì sao
amplification trong outage vẫn lớn hơn 1.0x.

#### Fallback model

Khi primary model không khả dụng, gateway chuyển
sang fallback-small.

Ưu điểm:
- Tăng availability.
- Giảm phụ thuộc vào primary model.
- Hạn chế ảnh hưởng của sự cố tới người dùng.

Nhược điểm:
- Có thể giảm chất lượng câu trả lời.
- Có thể phát sinh thêm provider calls.
- Không giải quyết triệt để rate limit nếu các
  model dùng chung token budget tại provider.

### B3. Trade-off giữa availability và latency

#### Kết quả thực nghiệm ratelimit

| Metric | Before | After | Thay đổi |
|---|---:|---:|---:|
| Success rate | 85.19% | 90.12% | +4.93 điểm % |
| Good rate | 85.19% | 81.48% | -3.71 điểm % |
| p95 TTFT | 172.6 ms | 1117.7 ms | +945.1 ms |
| Amplification | 1.000x | 1.333x | +33.3% |
| Request thành công | 69/81 | 73/81 | +4 |
| Good requests | 69/81 | 66/81 | -3 |
| Request thất bại | 12/81 | 8/81 | -4 |
| Provider calls | 81 | 108 | +27 |

#### Phân tích

Retry giúp phục hồi thêm 4 request thành công
khi provider bị giới hạn token.

Tuy nhiên, số request vừa thành công vừa đáp ứng
ngưỡng TTFT giảm từ 69 xuống 66.

Có 7 request thành công sau khi cải tiến policy
nhưng không đáp ứng ngưỡng TTFT 800 ms.

p95 TTFT tăng khoảng 6.48 lần, đạt 1117.7 ms,
vượt SLO 317.7 ms, tương đương 39.71%.

Số cuộc gọi tới provider tăng thêm 27,
tương đương tăng 33.3% để đạt thêm 4 request
thành công trong lần đo này.

Nguyên nhân chính là gateway phải chờ Retry-After
trước khi gửi lại request. Nếu Retry-After lớn hơn
800 ms, riêng thời gian chờ đã vượt latency SLO.

Giới hạn backoff 250 ms không được sử dụng để
rút ngắn Retry-After do provider yêu cầu.

#### Quyết định và đánh đổi

Đối với chatbot CSKH tương tác thời gian thực,
ưu tiên số request thành công trong giới hạn
latency thay vì chỉ tối đa hóa success rate.

Trong kịch bản ratelimit, việc phục hồi thêm
4 request chưa đủ để biện minh cho:

- p95 TTFT tăng 6.48 lần.
- Good rate giảm 3.71 điểm phần trăm.
- Provider calls tăng 33.3%.
- Latency SLO bị vi phạm.

Do đó, không nên tăng thêm số lần retry để
cố gắng đạt availability bằng mọi giá.

Trong production, có thể áp dụng:

- Deadline-aware retry: chỉ retry khi ngân sách
  thời gian còn lại đủ để hoàn thành request.
- Admission control: từ chối sớm khi hệ thống
  không còn đủ năng lực phục vụ.
- Per-tenant rate limit và token budget.
- Load shedding để bảo vệ các request đang xử lý.
- Provider fallback có quota độc lập nếu khả thi.

Giữ nguyên policy CP2 vì đã đạt các tiêu chí
errors và outage. Các cơ chế admission control,
fairness và load shedding sẽ được đánh giá
trong checkpoint tiếp theo.

Kết luận: Resilience không chỉ là tăng success rate,
mà còn phải cân bằng availability, latency,
chi phí và tải trên hệ thống.




## Phần C: Công bằng giữa tenant và load shedding

### C1. Lựa chọn tenant_rate_per_s và tenant_burst

Kịch bản fairness:

- Shop: 5 request/s.
- Noisy: 30 request/s.
- Tổng offered load: 35 request/s.
- Capacity ước tính của provider: 15 request/s.

Noisy neighbour xảy ra khi một tenant sử dụng
quá nhiều tài nguyên dùng chung, làm giảm
chất lượng dịch vụ của các tenant khác.

Cấu hình được lựa chọn ban đầu:

| Tham số | Before | After |
|---|---:|---:|
| tenant_rate_per_s | 1000 | 8 |
| tenant_burst | 1000 | 8 |
| max_inflight | 1000 | 12 |

Mỗi tenant có một token bucket độc lập,
được refill 8 token mỗi giây và có sức chứa
tối đa 8 token. Mỗi request tiêu thụ một token.

Lượng token được cập nhật theo công thức:

    tokens = min(burst, tokens + elapsed * rate)

Với shop gửi trung bình 5 request/s và noisy
bị giới hạn ở 8 request/s, tổng tải duy trì
ước tính là 13 request/s, thấp hơn capacity
15 request/s của provider.

Burst = 8 cho phép hấp thụ các đợt tăng tải
ngắn mà không từ chối ngay mọi request vượt
refill rate tức thời.

Sử dụng time.monotonic() để tính thời gian
refill, tránh ảnh hưởng khi đồng hồ hệ thống
thay đổi.

Sử dụng threading.Lock để bảo đảm thao tác
refill, kiểm tra và trừ token được thực hiện
an toàn khi nhiều request chạy đồng thời.

### C2. Load shedding và kết quả fairness

Gateway từ chối request bằng HTTP 503 khi:

- inflight >= 12; hoặc
- p95 TTFT gần đây >= 800 ms và inflight >= 6.

Không chỉ dựa vào p95 TTFT vì số liệu latency
cũ có thể khiến gateway tiếp tục từ chối
request ngay cả khi tải đã giảm.

Fail fast tốt hơn xếp hàng vô hạn vì:

- Request không phải chờ lâu để rồi thất bại.
- Bảo vệ tài nguyên cho request đang xử lý.
- Hạn chế queueing delay và tail latency.
- Giảm nguy cơ cascading failure.

HTTP 429 biểu thị tenant vượt quota.
HTTP 503 biểu thị hệ thống không đủ capacity
để tiếp nhận thêm request.

Tuy nhiên, 429 và 503 vẫn là request thất bại
khi tính availability và good rate.

Mục tiêu không phải tối đa hóa số request
bị từ chối, mà là duy trì goodput và bảo vệ
tenant bình thường trong điều kiện quá tải.

#### Kết quả thực nghiệm

Nguồn số liệu:

- `results/before/cp3/fairness.json`: policy CP2.
- `results/before/final-run/fairness.json`: policy CP3.

| Tenant | Policy | Good rate | p95 TTFT (ms) | HTTP 429 | HTTP 503 |
|---|---|---:|---:|---:|---:|
| shop | Before | 19.44% | 9790.6 | 0 | 4 |
| shop | After | 100.00% | 364.0 | 0 | 0 |
| noisy | Before | 9.51% | 9623.9 | 2 | 28 |
| noisy | After | 27.87% | 361.7 | 218 | 2 |

#### Phân tích kết quả

- Good rate của shop tăng từ 19.44% lên 100%, tương đương tăng 80.56 điểm phần trăm.
- Gateway từ chối 218 request của noisy bằng HTTP 429 do vượt quota của tenant.
- Gateway từ chối thêm 2 request của noisy bằng HTTP 503 thông qua load shedding.
- Token bucket hạn chế noisy neighbour chiếm tài nguyên dùng chung.
- Load shedding giúp từ chối sớm khi hệ thống quá tải thay vì tiếp tục tăng queueing delay.

Việc từ chối có kiểm soát các request vượt quota giúp bảo vệ capacity và latency của tenant shop. Mục tiêu không phải tối đa hóa success rate của noisy mà là duy trì chất lượng dịch vụ cho tenant hoạt động trong giới hạn cho phép.

#### Kiểm tra tiêu chí CP3

| Metric | Mục tiêu | Thực tế | Kết quả |
|---|---:|---:|---|
| shop.good_rate | >= 90% | 100.00% | PASS |

Kết luận: Policy CP3 đạt tiêu chí fairness. Token bucket kết hợp load shedding giúp bảo vệ tenant shop trước noisy neighbour gửi 30 request/s.

Fail fast phù hợp hơn xếp hàng không giới hạn trong kịch bản quá tải vì giúp bảo vệ tail latency và tài nguyên dành cho các request đã được tiếp nhận.

### C3. Token bucket trong môi trường production

Token bucket hiện tại lưu trạng thái trong
bộ nhớ của từng gateway process.

Khi triển khai nhiều replica, mỗi replica có
bucket riêng. Với 3 replica, tenant có thể
được phép gửi tổng cộng khoảng 24 request/s
thay vì quota toàn hệ thống là 8 request/s.

Giải pháp production:

1. Distributed rate limiting

   Sử dụng Redis với key theo tenant, lưu
   số token còn lại và thời điểm refill.

2. Atomic operation

   Sử dụng Redis Lua script để thực hiện
   refill, kiểm tra và trừ token nguyên tử.

   Điều này tránh race condition khi nhiều
   gateway replica xử lý cùng một tenant.

3. Token-aware quota

   Giới hạn theo số input token và output
   token thay vì chỉ đếm request.

   Một request 100 token và một request
   10,000 token không có cùng chi phí GPU.

   Có thể reserve token dựa trên prompt
   và max_tokens trước khi admission,
   sau đó reconcile theo usage thực tế.

4. Multi-level admission control

   Áp dụng quota theo tenant, model và
   giới hạn concurrency toàn hệ thống.

5. Observability

   Theo dõi good rate, p95 TTFT, queue depth,
   inflight, tỷ lệ 429/503 và token usage
   theo từng tenant.

6. Failure handling

   Khi Redis không khả dụng, sử dụng
   conservative local limit hoặc fail closed
   tùy mức độ quan trọng của dịch vụ.

Kết luận: Rate limiting cần bảo vệ công bằng
giữa tenant và phản ánh chi phí tài nguyên
thực tế, không chỉ số lượng HTTP request.



## Phần D: Capacity, đầu gối, Little's law

### D1. Capacity knee và goodput

Benchmark sử dụng tải open-loop với phân phối
Poisson, chia đều cho ba tenant shop, bank và batch.

Các mức tải:

4, 8, 12, 16, 20, 24, 28 request/s.

Mỗi mức tải chạy trong 6 giây với gateway
và provider mới.

Open-loop khác closed-loop ở chỗ request mới
được gửi theo lịch đến đã định, không phụ thuộc
vào thời gian hoàn thành request trước.

Điều này giúp quan sát queueing delay và
overload khi offered load vượt capacity.

Goodput là số request thành công và có
TTFT <= 800 ms trên mỗi giây.

Capacity knee là vùng mà khi tiếp tục tăng
offered load, goodput không còn tăng tương ứng.

Lab sử dụng first_step_below_slo_rps để xác định
bậc tải đầu tiên có good_rate dưới 99%.

Cần phân biệt bậc đầu tiên dưới SLO với
bậc đạt maximum goodput.

#### Kết quả thực nghiệm

Nguồn:
- results/before/cp4/ramp.csv
- results/before/cp4/ramp_meta.json
- results/before/final-run/ramp.csv
- results/before/final-run/ramp_meta.json

Before sử dụng policy CP2 với retry, breaker
và fallback nhưng chưa có admission control.

After sử dụng policy đã bổ sung per-tenant
token bucket và load shedding.


#### So sánh trước và sau admission control

| Metric | Before (CP2) | After (CP3) |
|---|---:|---:|
| First step below 99% good rate | 20 req/s | 16 req/s |
| Goodput tại offered load 28 req/s | 3.33 req/s | 16.83 req/s |
| Maximum goodput sau cải tiến | - | 17.00 req/s |
| Goodput retention tại 28 req/s | - | 99.00% |

#### Phân tích capacity knee

Bậc tải đầu tiên có good rate dưới 99% dịch chuyển
từ 20 req/s xuống 16 req/s sau khi áp dụng
token bucket và load shedding.

Điều này không có nghĩa capacity xử lý của
provider bị giảm tương ứng.

Admission control chủ động từ chối các request
vượt quota hoặc vượt giới hạn concurrency bằng
HTTP 429 và HTTP 503.

Các request bị từ chối vẫn được tính vào tổng
số request khi tính good rate, vì vậy good rate
có thể giảm sớm hơn.

Tuy nhiên, việc từ chối sớm giúp bảo vệ tài nguyên
cho các request đã được tiếp nhận và hạn chế
queueing delay.

Tại offered load 28 req/s:

- Goodput trước cải tiến: 3.33 req/s.
- Goodput sau cải tiến: 16.83 req/s.
- Mức tăng tuyệt đối: 13.50 req/s.
- Mức cải thiện: 16.83 / 3.33 = 5.05 lần.

Trước khi áp dụng admission control, request
tiếp tục đi vào hệ thống khi capacity đã bão hòa.
Queueing delay tăng làm nhiều request vượt
ngưỡng TTFT 800 ms.

Sau khi áp dụng admission control, gateway
chấp nhận phục vụ ít request hơn tổng offered
load, nhưng duy trì số response thành công
và đáp ứng latency SLO ở mức cao.

Đây là sự khác biệt giữa good rate và goodput:

- Good rate: tỷ lệ request tốt trên tổng request.
- Goodput: số request tốt trên mỗi giây.

Trong điều kiện overload, good rate có thể giảm
trong khi goodput vẫn được duy trì gần capacity
tối đa của hệ thống.

#### Kiểm tra tiêu chí CP4

    max_goodput_rps = 17.00
    goodput_at_28 = 16.83

    minimum_required = 0.8 * 17.00
                     = 13.60 req/s

    retention = 16.83 / 17.00
              = 0.99
              = 99.00%

| Tiêu chí | Mục tiêu | Thực tế | Kết quả |
|---|---:|---:|---|
| Goodput tại 28 req/s | >= 13.60 req/s | 16.83 req/s | PASS |
| Goodput retention | >= 80% | 99.00% | PASS |

Kết luận: Admission control giúp ngăn goodput
collapse khi offered load vượt capacity.

Bậc đầu tiên vi phạm good rate SLO xuất hiện
sớm hơn, nhưng hệ thống duy trì được 99% peak
goodput tại mức tải cao nhất của benchmark.


Tiêu chí CP4:

    goodput_at_28 / max_goodput_rps >= 0.8

### D2. Kiểm chứng Little's law

Little's law:

    L = lambda * W

Primary model main-large có 6 decode slot,
base TTFT = 120 ms và TPOT = 8 ms.

Với 32 output token:

    W_config = 0.120 + 31 * 0.008
             = 0.368 giây

Capacity lý thuyết theo cấu hình:

    lambda_max = 6 / 0.368
               = 16.30 request/s

Tính thêm capacity dựa trên latency trung bình
đo được từ results/before/final-run/baseline.requests.jsonl.


#### Tính toán dựa trên số liệu thực nghiệm

Nguồn: `results/before/final-run/baseline.requests.jsonl`.

Latency trung bình của các request thành công
được tính từ trường total_ms:

    mean_total_ms = 386.67 ms

Sử dụng giá trị này làm proxy cho thời gian
chiếm dụng một decode slot:

    W = 386.67 / 1000
      = 0.38667 giây

Primary model có 6 decode slot.

Giả sử các slot được sử dụng liên tục:

    L = 6

Áp dụng Little's law:

    L = lambda * W

    lambda = L / W
           = 6 / 0.38667
           = 15.52 req/s

#### So sánh với ramp benchmark

| Metric | Giá trị |
|---|---:|
| Mean baseline latency | 386.67 ms |
| Decode slots | 6 |
| Capacity theo cấu hình model | 16.30 req/s |
| Capacity ước tính từ latency thực tế | 15.52 req/s |
| Peak goodput đo được | 17.00 req/s |
| Sai lệch tuyệt đối | 1.48 req/s |
| Sai lệch tương đối | 9.54% |

Peak goodput đo được cao hơn khoảng 9.54%
so với capacity ước tính từ Little's law.

Các nguyên nhân có thể giải thích sai lệch:

- total_ms bao gồm HTTP overhead, gateway
  processing và có thể bao gồm queueing delay.
  Đây không phải thời gian chiếm dụng decode
  slot được đo trực tiếp.
- Độ dài input/output token và thời gian xử lý
  có thể thay đổi giữa các request.
- Fallback model có đặc điểm xử lý và số slot
  khác primary model nếu được sử dụng.
- Benchmark mỗi mức tải chỉ kéo dài 6 giây,
  chưa bảo đảm hệ thống ở trạng thái ổn định.
- Goodput được tính theo cửa sổ offered load
  của benchmark.

Little's law yêu cầu các đại lượng L, lambda và W
được đo trên cùng phạm vi hệ thống trong điều kiện
ổn định.

Việc sử dụng L = 6 và latency end-to-end chỉ
cho phép ước tính capacity, không phải kiểm chứng
chính xác thời gian chiếm dụng slot.

Kết luận: Ước tính 15.52 req/s tương đối gần
peak goodput thực nghiệm 17.00 req/s.

Little's law hữu ích cho capacity planning
ban đầu, nhưng cần benchmark thực tế để xác định
capacity có thể duy trì trong giới hạn SLO.

Latency end-to-end trong baseline được sử dụng
làm proxy cho service time vì có chứa overhead
gateway và có thể bao gồm queueing delay.

Không sử dụng TTFT p95 thay cho thời gian phục vụ
trung bình vì slot vẫn bị chiếm dụng trong
quá trình decode các token tiếp theo.

Capacity thực tế có thể thấp hơn lý thuyết do:

- Biến động thời gian prefill.
- Thread scheduling.
- HTTP và streaming overhead.
- Queueing delay.
- Admission control và token bucket.
- Yêu cầu TTFT trong SLO.

### D3. Sizing cho 60 request/s

Giả sử mỗi provider replica có capacity
được xác định từ kết quả ramp benchmark.

Sử dụng target utilization 80% để có headroom
cho burst và biến động tải.

Công thức:

    N = ceil(60 / (capacity_per_replica * 0.8))


#### Capacity planning cho 60 request/s

Không sử dụng maximum goodput 17 req/s làm
capacity an toàn cho mỗi replica.

Kết quả ramp cho thấy mức tải cao nhất được
kiểm thử mà vẫn đạt good rate >= 99%
là 12 req/s.

Do đó, lựa chọn:

    capacity_per_replica = 12 req/s
    target_traffic = 60 req/s
    target_utilization = 0.8

Capacity sử dụng trên mỗi replica:

    effective_capacity = 12 * 0.8
                       = 9.6 req/s

Số provider replica cần thiết:

    N = ceil(60 / 9.6)
      = ceil(6.25)
      = 7 replicas

#### So sánh phương án sizing

| Metric | Giá trị |
|---|---:|
| Target traffic | 60 req/s |
| Peak goodput mỗi replica | 17 req/s |
| SLO-compliant capacity mỗi replica | 12 req/s |
| Target utilization | 80% |
| Minimum replicas không có headroom | 5 |
| Recommended provider replicas | 7 |
| Tổng SLO-compliant capacity | 84 req/s |
| Capacity tại target utilization | 67.2 req/s |
| Utilization thực tế tại 60 req/s | 71.43% |
| Spare capacity | 28.57% |
| Decode slots tổng cộng | 42 |

Với 7 provider replica, tải trung bình
trên mỗi replica là:

    60 / 7 = 8.57 req/s

Mức tải này thấp hơn capacity 12 req/s
đã được kiểm thử và đáp ứng good rate >= 99%.

Nếu một provider replica gặp sự cố,
6 replica còn lại có thể tiếp nhận trung bình:

    60 / 6 = 10 req/s/replica

Mức này vẫn thấp hơn 12 req/s nhưng vượt
target utilization 80%.

Khả năng chịu lỗi này chỉ là ước tính
và cần kiểm chứng bằng failover benchmark.

#### Giả định kiến trúc

- Load balancer phân phối tải tương đối đều
  giữa các provider replica.
- Mỗi provider replica có 6 decode slot độc lập.
- Các replica có tài nguyên tính toán và
  token budget đủ để không tạo bottleneck chung.
- Workload có phân phối input/output token
  tương đương với benchmark.
- Capacity có khả năng scale gần tuyến tính.
- Gateway không trở thành bottleneck.
- Distributed rate limiter duy trì quota nhất
  quán giữa các gateway replica.

Có thể triển khai tối thiểu 2 gateway replica
để tăng tính sẵn sàng, nhưng cần benchmark riêng
để xác nhận đủ khả năng xử lý 60 req/s.

Kết luận: Đề xuất ban đầu là 7 provider replica
và tối thiểu 2 gateway replica.

Sử dụng SLO-compliant capacity thay vì peak
goodput giúp giảm nguy cơ sizing thiếu capacity
khi triển khai hệ thống thực tế.

Cần thực hiện benchmark với tải 60 req/s,
soak test và failover test trước khi xác nhận
cấu hình production.


Giả định:

- Các provider replica có capacity tương đương.
- Mỗi replica có decode slot độc lập.
- Load balancer phân phối tải tương đối đều.
- Workload có input/output token tương đương lab.
- Không có bottleneck chung về GPU, mạng hoặc quota.
- Capacity có thể scale gần tuyến tính.

Gateway cần scale độc lập với provider.

Có thể triển khai tối thiểu 2 gateway replica
để tránh single point of failure, nhưng số replica
đủ cho 60 request/s cần được kiểm chứng bằng
benchmark riêng.

Token bucket phân tán cần chia sẻ trạng thái
quota qua Redis và thực hiện cập nhật nguyên tử.

Tăng số gateway replica không tự động tăng
capacity inference nếu provider vẫn chỉ có
6 decode slot.

Giới hạn: mỗi mức tải chỉ chạy 6 giây.
Kết quả chưa đủ để cam kết SLO dài hạn.
Cần benchmark lặp lại và soak test trong
môi trường production trước khi chốt capacity.

## Phần E: Cảnh báo, runbook, postmortem

### E1. Multi-window burn-rate alerting

Availability SLO = 99% trong 30 ngày.

Error budget = 1 - 0.99 = 0.01.

Burn rate = observed error ratio / error budget.

Ví dụ error rate 25% tương ứng burn rate 25x.

Cửa sổ SLO 30 ngày tương đương 720 giờ.

Công thức quy đổi theo tải không đổi:

    budget_percent = burn_rate * window_hours / 720 * 100

| Rule | Severity | Long window | Short window | Burn rate | Budget |
|---|---|---|---|---:|---:|
| page-fast | page | 1h | 5m | 14.4x | 2% |
| page-slow | page | 6h | 30m | 6x | 5% |
| ticket-chronic | ticket | 72h | 6h | 1x | 10% |

- page-fast: 14.4 * 1 / 720 = 2% budget.
- page-slow: 6 * 6 / 720 = 5% budget.
- ticket-chronic: 1 * 72 / 720 = 10% budget.

Các tỷ lệ trên giả định lưu lượng không đổi.
Timeline thực tế có tải ngày/đêm nên budget
tiêu thụ được tính theo số request thực tế.

Một rule chỉ kích hoạt khi burn rate vượt
ngưỡng ở cả cửa sổ dài và cửa sổ ngắn.

Cửa sổ dài xác nhận mức tiêu thụ error budget
đáng kể. Cửa sổ ngắn xác nhận sự cố còn tiếp diễn.

Page yêu cầu on-call xử lý ngay.
Ticket dùng cho vấn đề kéo dài nhưng chưa cần
đánh thức on-call.

Không sử dụng error rate tức thời làm điều kiện
page duy nhất vì có thể tạo alert fatigue.

#### Kết quả thực nghiệm

Nguồn: `results/alerts.json`.

| Incident | Error rate | Duration (min) | Budget consumed | Page delay (min) | Ticket delay (min) |
|---|---:|---:|---:|---:|---:|
| fast_burn | 25.00% | 60 | 4.66% | 34 | N/A |
| slow_burn | 8.00% | 360 | 2.40% | 273 | N/A |
| blip | 30.00% | 3 | 0.29% | N/A | N/A |
| chronic | 2.00% | 4320 | 19.13% | N/A | 2200 |

Budget consumed trong kết quả lab là phần
error budget bị tiêu do lỗi vượt mức background,
tính theo lưu lượng request của timeline mô phỏng.

| Tiêu chí | Kết quả |
|---|---|
| fast_burn được page | PASS |
| slow_burn được page | PASS |
| chronic được ticket | PASS |
| chronic không bị page | PASS |
| blip không bị page | PASS |
| noise_pages = 0 | PASS |

Kết luận: Multi-window alerting phát hiện đủ
ba sự cố cần xử lý và không tạo page do blip
hoặc các spike ngắn ngoài sự cố.

### E2. Runbook: page-fast

**Service:** cskh-agent-gateway.

**Trigger:** burn rate > 14.4x trong cả
cửa sổ 60 phút và 5 phút.

**Owner:** SRE on-call.

#### 1. Xác nhận và đánh giá sự cố

Trong 5 phút đầu:

- Acknowledge cảnh báo.
- Xác định thời điểm bắt đầu và tenant bị ảnh hưởng.
- Kiểm tra success rate, good rate, p95 TTFT,
  TPOT và error-budget burn rate.
- Kiểm tra request rate, inflight, queue depth,
  provider errors và fallback share.
- Kiểm tra tỷ lệ HTTP 429, 503 và retry amplification.
- Xem provider status và thay đổi deploy gần nhất.

#### 2. Khoanh vùng bằng log và trace

Nguồn log tham khảo:

- `results/chaos-errors.requests.jsonl`
- `results/chaos-outage.requests.jsonl`
- `results/fairness.requests.jsonl`

Các field cần kiểm tra:

| Field | Mục đích |
|---|---|
| correlation_id | Liên kết request với trace |
| tenant | Xác định tenant bị ảnh hưởng |
| status | Phân loại lỗi HTTP |
| reason | Phân biệt quota, shedding và lỗi upstream |
| model | Xác định model đang phục vụ |
| attempts | Phát hiện retry amplification |
| fallback | Kiểm tra fallback đã hoạt động |
| ttft_ms | Độ trễ token đầu tiên |
| tpot_ms | Tốc độ decode |
| total_ms | Latency end-to-end |

Dùng correlation_id để tìm span tương ứng
và xác định thời gian chờ hoặc lỗi upstream.

Kiểm tra GenAI span attributes để xác định
model, provider và token usage.

Không ghi prompt chứa PII hoặc API key vào log.

#### 3. Giảm thiểu theo thứ tự

1. Nếu primary model lỗi, xác nhận circuit breaker
   hoạt động và fallback-small đang được sử dụng.

2. Nếu fallback chưa được bật, kích hoạt fallback
   qua quy trình thay đổi cấu hình được phê duyệt.

3. Giới hạn retry, sử dụng full jitter và tôn trọng
   Retry-After để không tạo retry storm.

4. Nếu một tenant gây quá tải, siết token bucket
   của tenant đó thay vì giảm quota đồng loạt.

5. Điều chỉnh admission control để bảo vệ TTFT
   và goodput của các request đang được xử lý.

6. Nếu capacity vẫn thiếu, bổ sung provider replica
   hoặc chuyển sang provider dự phòng có quota độc lập.

7. Nếu sự cố xuất hiện sau deploy, rollback bản
   deploy gây lỗi nếu có bằng chứng phù hợp.

Mỗi thay đổi cần ghi thời điểm, người thực hiện
và số liệu trước/sau.

#### 4. Escalation

- Escalate cho provider owner nếu lỗi upstream
  kéo dài hoặc primary và fallback cùng lỗi.
- Escalate cho incident commander nếu ảnh hưởng
  nhiều tenant, burn rate tiếp tục tăng hoặc
  chưa giảm thiểu được sau 15 phút.
- Thông báo product/support nếu sự cố ảnh hưởng
  khách hàng và cần cập nhật trạng thái dịch vụ.

#### 5. Recovery và đóng sự cố

Xác nhận:

- Success rate >= 99%.
- p95 TTFT <= 800 ms.
- Burn rate trở về dưới ngưỡng cảnh báo.
- Goodput và inflight ổn định.
- Không còn retry storm hoặc lỗi upstream bất thường.

Theo dõi tối thiểu 15 phút sau phục hồi.
Kiểm tra lại cửa sổ ngắn và dài để tránh
đóng sự cố quá sớm.

Ghi nhận thời điểm phục hồi, tổng budget
đã tiêu, các thay đổi đã thực hiện và
lập postmortem.

Các mốc 5/15 phút là mục tiêu vận hành đề xuất,
không phải thời gian xử lý đã đo trong lab.

### E3. Blameless postmortem: fast_burn

**Loại:** Sự cố mô phỏng trong timeline 30 ngày.

**Tóm tắt:** Dịch vụ CSKH có error ratio 25%
trong 60 phút, tương ứng burn rate danh nghĩa 25x.
Cảnh báo page-fast/page được phát hiện sau
34 phút kể từ khi sự cố bắt đầu.

**Tác động:** Sự cố tiêu thụ 4.66% error
budget theo số liệu request-weighted trong
`results/alerts.json`.

Request lỗi làm giảm availability.
Timeline không cung cấp số khách hàng duy nhất
bị ảnh hưởng hoặc chất lượng nội dung phản hồi.

**Timeline (thời gian tương đối của mô phỏng):**

| Thời điểm | Sự kiện |
|---|---|
| Day 6, 10:00 | Error ratio tăng lên 25% |
| Day 6, 10:34 | Cảnh báo page đầu tiên |
| Day 6, 11:00 | Sự cố mô phỏng kết thúc |

**Nguyên nhân gốc giả định:** Provider upstream
bị suy giảm availability do lỗi hạ tầng hoặc
quá tải. Đây là giả thuyết cần xác nhận bằng
provider metrics và trace, không phải nguyên
nhân đã được chứng minh bởi timeline.

**Điều làm tốt:** Multi-window alerting phát hiện
sự cố và phân biệt được với các spike ngắn.
Các cơ chế retry, circuit breaker và fallback
đã được kiểm chứng riêng ở CP2.

**Điều cần cải thiện:** Bổ sung quota độc lập
cho fallback, deadline-aware retry và dashboard
burn rate theo tenant. Cần diễn tập failover
để kiểm chứng thời gian phục hồi thực tế.

| Action item | Owner đề xuất | Deadline |
|---|---|---|
| Dashboard burn rate và tenant SLI | SRE | T+3 ngày |
| Deadline-aware retry | Gateway engineer | T+7 ngày |
| Kiểm tra quota và fallback capacity | Platform engineer | T+7 ngày |
| Diễn tập outage và kiểm tra runbook | SRE lead | T+14 ngày |

T là ngày hoàn tất postmortem.

Không quy trách nhiệm cho cá nhân. Tập trung
vào thiết kế hệ thống, khả năng quan sát và
quy trình ứng phó.

Timeline kết thúc theo kịch bản được lập trình.
Lab không ghi nhận hành động mitigation thực tế
của on-call nên không khẳng định rằng các hành
động trong runbook đã được thực hiện.


## Ghi chú dùng AI

**Công cụ sử dụng:** ChatGPT (OpenAI).

**Mục đích sử dụng:**

- **CP1:** Hỗ trợ giải thích SLI, SLO, SLA,
  TTFT, TPOT và error budget; viết script
  kiểm chứng p95 TTFT từ request logs.

- **CP2:** Hỗ trợ triển khai retry, exponential
  backoff, full jitter, circuit breaker và
  fallback; xây dựng script ablation experiment
  với 5 phiên bản policy; phân tích trade-off
  giữa availability, latency và amplification.

- **CP3:** Hỗ trợ triển khai thread-safe
  TokenBucket, load shedding và lựa chọn
  tham số admission control; phân tích
  kết quả fairness trước và sau cải tiến.

- **CP4:** Hỗ trợ phân tích capacity knee,
  goodput collapse, áp dụng Little's Law
  và tính số replica cần thiết cho 60 req/s.

- **CP5:** Hỗ trợ cấu hình multi-window
  burn-rate alerting, tính error budget,
  xây dựng runbook và postmortem.

- Hỗ trợ debugging, tạo script kiểm tra,
  định dạng bảng Markdown và soạn báo cáo.

**Kiểm chứng kết quả:**

Các số liệu thực nghiệm trong báo cáo được
lấy từ benchmark chạy trên máy cá nhân,
không sử dụng số liệu giả lập do AI tự tạo
để thay thế kết quả benchmark.

Mã nguồn và cấu hình do AI đề xuất được
kiểm tra thông qua các lệnh benchmark,
đối chiếu request logs, policy hash và
các tiêu chí định lượng của từng checkpoint.

Các giả định về production sizing, nguyên nhân
sự cố và phương án xử lý được phân biệt với
kết quả thực nghiệm của lab.

AI được sử dụng xuyên suốt quá trình triển khai
và soạn thảo báo cáo. Người thực hiện chịu
trách nhiệm kiểm tra, xác nhận kết quả và
nội dung cuối cùng trước khi nộp.
