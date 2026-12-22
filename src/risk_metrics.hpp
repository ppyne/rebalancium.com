#pragma once

// Sampled portfolio risk, with actual elapsed time even across quote gaps.
struct RiskMetrics {
    std::int64_t start,previous_time,peak_time,trough_time;
    double previous,peak,worst=0,previous_weight;
    std::int64_t underwater=0,recovery=0;
    bool recovered=false;
    long double log_sum=0,log_square=0,log_time=0,time_square=0;
    long double arithmetic_sum=0,downside_square=0,exposure_seconds=0;
    RiskMetrics(std::int64_t time,double value,double weight)
        :start(time),previous_time(time),peak_time(time),trough_time(time),
         previous(value),peak(value),previous_weight(weight) {}
    void observe(std::int64_t time,double value,double weight) {
        auto dt=time-previous_time;
        long double log_return=std::log(static_cast<long double>(value)/previous);
        long double ret=static_cast<long double>(value)/previous-1;
        log_sum+=log_return;
        log_square+=log_return*log_return;
        log_time+=log_return*dt;
        time_square+=static_cast<long double>(dt)*dt;
        arithmetic_sum+=ret;
        if(ret<0) downside_square+=ret*ret;
        exposure_seconds+=static_cast<long double>(previous_weight)*dt;
        if(value>=peak) {
            if(previous<peak) {
                underwater=std::max(underwater,time-peak_time);
                if(worst>0 && !recovered) {
                    recovery=time-trough_time;
                    recovered=true;
                }
            }
            peak=value;
            peak_time=time;
        } else {
            underwater=std::max(underwater,time-peak_time);
            auto dd=1-value/peak;
            if(dd>worst) {
                worst=dd;
                trough_time=time;
                recovered=false;
            }
        }
        previous=value;
        previous_weight=weight;
        previous_time=time;
    }
    long double elapsed() const { return previous_time-start; }
    double volatility_pct() const {
        auto drift=log_sum/elapsed();
        auto residual=std::max(0.L,log_square-2*drift*log_time+drift*drift*time_square);
        return 100*std::sqrt(residual*seconds_per_year/elapsed());
    }
    double downside() const { return std::sqrt(downside_square*seconds_per_year/elapsed()); }
    double sortino() const { return arithmetic_sum*seconds_per_year/elapsed()/downside(); }
    double exposure_pct() const { return 100*exposure_seconds/elapsed(); }
    void print(std::ostream& out) const {
        out<<','<<volatility_pct()<<',';
        if(downside()>1e-14 && std::isfinite(sortino())) out<<sortino();
        out<<','<<underwater/86400.<<',';
        if(worst>0 && recovered) out<<recovery/86400.;
        out<<','<<exposure_pct();
    }
};
