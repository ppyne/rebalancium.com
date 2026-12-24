#pragma once
#include <numeric>
#include <deque>

// A shared cash account, multiple spot holdings, and causal trend/volatility
// decisions on exact common closes. No leverage, shorting, or forward fill.
struct IndividualProfile {
    std::string name;
    double floor,multiplier;
    bool balanced;
};

IndividualProfile individual_profile(const std::string& name) {
    if(name=="conservative") return {name,.95,3,false};
    if(name=="defensive") return {name,.90,3,false};
    if(name=="balanced") return {name,.90,3,true};
    if(name=="growth") return {name,.80,5,false};
    throw std::runtime_error("Unknown individual profile: "+name);
}

struct PortfolioConfig {
    Config account;
    std::vector<std::pair<std::string,std::string>> assets,observers;
    std::size_t lookback=4800,momentum=2160,volatility=720,confirm=2;
    double risk_on=.8,risk_off=.2,target_vol=.30,band=.05,breadth=.5,on_breadth=-1;
    bool controllers=false,benchmarks=false,all_signals=true,protection=false;
    std::size_t execution_delay=0,periodic_checks=30;
    double buy_max_cost=std::numeric_limits<double>::infinity(),shock_fraction=0;
    std::string shock_at;
    double floor_fraction=.90,floor_multiplier=3,drawdown_limit=.15,recovery_increment=.05;
    std::size_t entry_confirm=5,exit_confirm=1,momentum_filter=1;
    bool exponential_ma=false;
    int entry_quorum=-1,exit_quorum=-1;
    double entry_breadth=.75,exit_breadth=.50,strong_trend=.20,strong_vol=.50;
    std::vector<std::string> excluded_signals;
    std::string start,end,equity,journal,correlations,diagnostics,individual;
    std::vector<std::pair<std::int64_t,IndividualProfile>> profile_changes;
    std::vector<std::pair<std::int64_t,std::int64_t>> individual_skips;
    PortfolioConfig() { account.weight=.55; account.step=24; }
};

void portfolio_usage() {
    std::cout<<"Usage: rebalancium portfolio --asset NAME=CSV --asset NAME=CSV [options]\n"
      "  --asset NAME=CSV     Repeat for 2-12 tradable assets; exact common closes\n"
      "  --observe NAME=CSV   Extra signal-only series (12 total maximum)\n"
      "  --signal-universe held|all  Use held assets or all aligned assets (all)\n"
      "  --exclude-signal NAME  Omit a sensor from global signals (repeatable)\n"
      "  --diagnostics FILE  Compact cash-start controller NAV/holdings/fees series\n"
      "  --benchmarks 0|1    Add 10/20/30/40% buy-hold and fixed-band controls (0)\n"
      "  --start DATE --end DATE   Evaluation boundaries (exact common closes)\n"
      "  --lookback N --momentum N --vol-window N   Observation counts (4800,2160,720)\n"
      "  --step N             Check interval (24)\n"
      "  --execution-delay N  Additional common closes between decision and execution (0)\n"
      "  --periodic-checks N  Checks per periodic benchmark rebalance (30)\n"
      "  --buy-max-cost-bps N  Reject expensive purchases only\n"
      "  --shock-at DATE --shock-pct P  Synthetic permanent common price drop\n"
      "  --weight P           Initial total risky exposure and fixed benchmark (55%)\n"
      "  --risk-on P --risk-off P  Total sleeve budget factors (80%,20%)\n"
      "  --target-vol P       Indicative covariance-based annual vol cap (30%)\n"
      "  --band P             Actual per-asset weight deviation (5 pp); zero exits bypass it\n"
      "  --min-breadth P      Minimum bullish asset fraction for breadth gate (50%)\n"
      "  --risk-on-breadth P  Upper regime threshold (max of 75% and min-breadth)\n"
      "  --confirm N          Consecutive qualifying checks for risk increases (2)\n"
      "  --controllers 0|1   Enable four cash-start controller experiments (0)\n"
      "  --protection 0|1   Add capital-protection experiments and periodic controls (0)\n"
      "  --individual PROFILE  Cash-start individual account (requires protection)\n"
      "  --profile-at DATE=PROFILE  Apply at first scheduled decision at/after DATE\n"
      "  --individual-skip FROM,TO  Suppress individual fills on inclusive close range\n"
      "  --floor P --floor-multiplier N --drawdown-limit P --recovery-increment P\n"
      "  --entry-breadth P --exit-breadth P   Controller thresholds (75%,50%)\n"
      "  --ma sma|ema      Trend moving average (sma)\n"
      "  --momentum-filter N  EMA span of lagged momentum (1 = raw)\n"
      "  --entry-quorum N --exit-quorum N  Absolute hysteresis counts (both required)\n"
      "  --entry-confirm N --exit-confirm N  Controller confirmation counts (5,1)\n"
      "  --strong-trend P --strong-vol P     Full-strength gap (20%) and vol cap (50%)\n"
      "  --capital N --fee-bps N --fixed-fee N --cash-apy P\n"
      "  --min-trade N --max-cost-bps N\n"
      "  --output FILE --equity FILE --trades FILE --correlations FILE\n";
}

PortfolioConfig parse_portfolio(int argc,char** argv) {
    PortfolioConfig g;
    auto& c=g.account;
    for(int i=2;i<argc;++i) {
        std::string k=argv[i];
        if(++i>=argc) throw std::runtime_error("Missing value for "+k);
        std::string v=argv[i];
        if(k=="--asset" || k=="--observe") {
            auto pos=v.find('=');
            if(pos==std::string::npos || pos==0 || pos+1==v.size() ||
               !std::regex_match(v.substr(0,pos),std::regex("[A-Za-z0-9_-]+")))
                throw std::runtime_error("Expected "+k+" NAME=CSV");
            auto name=v.substr(0,pos),path=v.substr(pos+1);
            for(const auto& a:g.assets)
                if(a.first==name || same_file(a.second,path))
                    throw std::runtime_error("Duplicate portfolio asset or input");
            for(const auto& a:g.observers)
                if(a.first==name || same_file(a.second,path))
                    throw std::runtime_error("Duplicate portfolio asset or input");
            (k=="--asset"?g.assets:g.observers).emplace_back(name,path);
        } else if(k=="--lookback") g.lookback=positive_integer(v,1000000000);
        else if(k=="--momentum") g.momentum=positive_integer(v,1000000000);
        else if(k=="--vol-window") g.volatility=positive_integer(v,1000000000);
        else if(k=="--step") c.step=positive_integer(v,1000000000);
        else if(k=="--execution-delay") {
            double d=number(v);
            if(d<0 || d>1000000000 || std::floor(d)!=d) throw std::runtime_error("Invalid execution delay");
            g.execution_delay=static_cast<std::size_t>(d);
        }
        else if(k=="--periodic-checks") g.periodic_checks=positive_integer(v,1000000000);
        else if(k=="--buy-max-cost-bps") g.buy_max_cost=number(v)/10000;
        else if(k=="--shock-at") g.shock_at=v;
        else if(k=="--shock-pct") g.shock_fraction=number(v)/100;
        else if(k=="--confirm") g.confirm=positive_integer(v,1000000000);
        else if(k=="--weight") c.weight=number(v)/100;
        else if(k=="--risk-on") g.risk_on=number(v)/100;
        else if(k=="--risk-off") g.risk_off=number(v)/100;
        else if(k=="--target-vol") g.target_vol=number(v)/100;
        else if(k=="--band") g.band=number(v)/100;
        else if(k=="--min-breadth") g.breadth=number(v)/100;
        else if(k=="--risk-on-breadth") {
            g.on_breadth=number(v)/100;
            if(g.on_breadth<=0 || g.on_breadth>1) throw std::runtime_error("Invalid risk-on breadth");
        }
        else if(k=="--controllers") {
            if(v!="0" && v!="1") throw std::runtime_error("Expected --controllers 0 or 1");
            g.controllers=v=="1";
        }
        else if(k=="--protection") {
            if(v!="0" && v!="1") throw std::runtime_error("Expected --protection 0 or 1");
            g.protection=v=="1";
        }
        else if(k=="--individual") { individual_profile(v); g.individual=v; }
        else if(k=="--profile-at") {
            auto pos=v.find('=');
            if(pos==std::string::npos) throw std::runtime_error("Expected DATE=PROFILE");
            g.profile_changes.emplace_back(timestamp(v.substr(0,pos)),individual_profile(v.substr(pos+1)));
        }
        else if(k=="--individual-skip") {
            auto pos=v.find(',');
            if(pos==std::string::npos) throw std::runtime_error("Expected FROM,TO");
            auto from=timestamp(v.substr(0,pos)),to=timestamp(v.substr(pos+1));
            if(from>to) throw std::runtime_error("Invalid skip range");
            g.individual_skips.emplace_back(from,to);
        }
        else if(k=="--floor") g.floor_fraction=number(v)/100;
        else if(k=="--floor-multiplier") g.floor_multiplier=number(v);
        else if(k=="--drawdown-limit") g.drawdown_limit=number(v)/100;
        else if(k=="--recovery-increment") g.recovery_increment=number(v)/100;
        else if(k=="--benchmarks") {
            if(v!="0" && v!="1") throw std::runtime_error("Expected --benchmarks 0 or 1");
            g.benchmarks=v=="1";
        }
        else if(k=="--signal-universe") {
            if(v!="held" && v!="all") throw std::runtime_error("Expected held or all");
            g.all_signals=v=="all";
        }
        else if(k=="--exclude-signal") g.excluded_signals.push_back(v);
        else if(k=="--diagnostics") g.diagnostics=v;
        else if(k=="--entry-breadth") g.entry_breadth=number(v)/100;
        else if(k=="--exit-breadth") g.exit_breadth=number(v)/100;
        else if(k=="--ma") {
            if(v!="sma" && v!="ema") throw std::runtime_error("Expected --ma sma or ema");
            g.exponential_ma=v=="ema";
        }
        else if(k=="--momentum-filter") g.momentum_filter=positive_integer(v,1000000000);
        else if(k=="--entry-quorum" || k=="--exit-quorum") {
            auto value=number(v);
            if(value<0 || value>12 || std::floor(value)!=value)
                throw std::runtime_error("Invalid absolute quorum");
            (k=="--entry-quorum"?g.entry_quorum:g.exit_quorum)=static_cast<int>(value);
        }
        else if(k=="--entry-confirm") g.entry_confirm=positive_integer(v,1000000000);
        else if(k=="--exit-confirm") g.exit_confirm=positive_integer(v,1000000000);
        else if(k=="--strong-trend") g.strong_trend=number(v)/100;
        else if(k=="--strong-vol") g.strong_vol=number(v)/100;
        else if(k=="--start") g.start=v;
        else if(k=="--end") g.end=v;
        else if(k=="--output") c.output=v;
        else if(k=="--equity") g.equity=v;
        else if(k=="--trades") g.journal=v;
        else if(k=="--correlations") g.correlations=v;
        else if(k=="--capital") c.capital=number(v);
        else if(k=="--fee-bps") c.fee=number(v)/10000;
        else if(k=="--fixed-fee") c.fixed=number(v);
        else if(k=="--cash-apy") c.apy=number(v)/100;
        else if(k=="--min-trade") c.min_trade=number(v);
        else if(k=="--max-cost-bps") c.max_cost=number(v)/10000;
        else throw std::runtime_error("Unknown portfolio option: "+k);
    }
    if(g.on_breadth<0) g.on_breadth=std::max(.75,g.breadth);
    if(g.assets.size()<2 || g.assets.size()+g.observers.size()>12 || c.capital<=0 || c.weight<0 || c.weight>1 ||
       c.fee<0 || c.fee>=1 || c.fixed<0 || c.apy<=-1 || c.min_trade<0 || c.max_cost<0 ||
       g.risk_off<0 || g.risk_on>1 || g.risk_off>=g.risk_on || g.target_vol<=0 ||
       g.band<0 || g.band>=1 || g.breadth<=0 || g.breadth>1 || g.on_breadth<g.breadth || g.on_breadth>1 || g.volatility<2)
        throw std::runtime_error("Portfolio parameter out of range (requires 2-12 held assets, 12 total maximum)");
    if(g.controllers && (g.exit_breadth<0 || g.entry_breadth>1 ||
       g.entry_breadth<=g.exit_breadth || g.strong_trend<=0 || g.strong_vol<g.target_vol))
        throw std::runtime_error("Invalid controller thresholds or volatility caps");
    if(g.execution_delay>c.step || g.buy_max_cost<0 || g.shock_fraction<0 || g.shock_fraction>=1 ||
       (g.shock_at.empty()!=(g.shock_fraction==0)))
        throw std::runtime_error("Invalid stress parameters (delay must not exceed step; shock needs date and positive drop)");
    if(g.protection && (!g.controllers || g.floor_fraction<=0 || g.floor_fraction>=1 ||
       g.floor_multiplier<=0 || g.drawdown_limit<=0 || g.drawdown_limit>=1 ||
       g.recovery_increment<=0 || g.recovery_increment>1))
        throw std::runtime_error("Invalid protection parameters; requires controllers");
    if((!g.individual.empty() && (!g.protection || g.execution_delay!=0)) ||
       (g.individual.empty() && (!g.profile_changes.empty() || !g.individual_skips.empty())))
        throw std::runtime_error("Individual account requires protection and zero additional delay");
    for(std::size_t j=1;j<g.profile_changes.size();++j)
        if(g.profile_changes[j-1].first>=g.profile_changes[j].first)
            throw std::runtime_error("Profile changes must be strictly chronological");
    if(!g.diagnostics.empty() && !g.controllers)
        throw std::runtime_error("Diagnostics requires --controllers 1");
    std::vector<std::string> sensors;
    for(const auto& a:g.assets) sensors.push_back(a.first);
    if(g.all_signals) for(const auto& a:g.observers) sensors.push_back(a.first);
    for(const auto& name:g.excluded_signals) {
        auto it=std::find(sensors.begin(),sensors.end(),name);
        if(it==sensors.end()) throw std::runtime_error("Unknown, inactive or duplicate excluded sensor: "+name);
        sensors.erase(it);
    }
    if(sensors.empty()) throw std::runtime_error("At least one signal sensor is required");
    if(g.entry_quorum>=0 || g.exit_quorum>=0) {
        if(!g.controllers || g.exit_quorum<0 || g.entry_quorum<=g.exit_quorum ||
           g.entry_quorum>static_cast<int>(sensors.size()))
            throw std::runtime_error("Absolute quorum requires both counts, 0 <= exit < entry <= active sensors");
        g.entry_breadth=static_cast<double>(g.entry_quorum)/sensors.size();
        g.exit_breadth=static_cast<double>(g.exit_quorum)/sensors.size();
    }
    std::sort(g.assets.begin(),g.assets.end());
    std::sort(g.observers.begin(),g.observers.end());
    std::vector<std::string> paths{c.output,g.equity,g.journal,g.correlations,g.diagnostics};
    for(const auto& a:g.assets) paths.push_back(a.second);
    for(const auto& a:g.observers) paths.push_back(a.second);
    for(std::size_t i=0;i<paths.size();++i)
        for(std::size_t j=i+1;j<paths.size();++j)
            if(same_file(paths[i],paths[j])) throw std::runtime_error("Input and report files must be distinct");
    return g;
}

struct CommonQuote {
    std::string date;
    std::int64_t seconds;
    std::vector<double> prices;
};

std::vector<CommonQuote> common_quotes(const PortfolioConfig& g) {
    std::vector<std::vector<Quote>> raw;
    for(const auto& a:g.assets) raw.push_back(read_csv(a.second));
    for(const auto& a:g.observers) raw.push_back(read_csv(a.second));
    std::vector<std::size_t> index(raw.size());
    std::vector<CommonQuote> q;
    for(const auto& first:raw.front()) {
        bool all=true;
        for(std::size_t j=1;j<raw.size();++j) {
            while(index[j]<raw[j].size() && raw[j][index[j]].seconds<first.seconds) ++index[j];
            if(index[j]==raw[j].size() || raw[j][index[j]].seconds!=first.seconds) all=false;
        }
        if(!all) continue;
        CommonQuote row{first.date,first.seconds,{first.price}};
        for(std::size_t j=1;j<raw.size();++j) row.prices.push_back(raw[j][index[j]].price);
        q.push_back(std::move(row));
    }
    for(std::size_t j=0;j<raw.size();++j)
        std::cerr<<(j<g.assets.size()?g.assets[j].first:g.observers[j-g.assets.size()].first)<<": "<<q.size()<<" common closes, "
                 <<raw[j].size()-q.size()<<" unmatched closes excluded\n";
    return q;
}

// Centered time-normalized covariance of log increments on the preceding
// observation window. Drift is estimated per elapsed second, then removed.
std::vector<double> portfolio_covariance(const std::vector<CommonQuote>& q,
        const std::vector<std::vector<double>>& logs,std::size_t k,std::size_t window) {
    std::size_t n=logs[k].size();
    std::vector<long double> sums(n),time_sums(n),products(n*n);
    long double dt2=0,elapsed=q[k].seconds-q[k-window].seconds;
    for(std::size_t i=k-window+1;i<=k;++i) {
        auto dt=q[i].seconds-q[i-1].seconds;
        dt2+=static_cast<long double>(dt)*dt;
        for(std::size_t j=0;j<n;++j) {
            sums[j]+=logs[i][j];
            time_sums[j]+=static_cast<long double>(logs[i][j])*dt;
            for(std::size_t z=0;z<=j;++z)
                products[j*n+z]+=static_cast<long double>(logs[i][j])*logs[i][z];
        }
    }
    std::vector<double> cov(n*n);
    for(std::size_t j=0;j<n;++j)
        for(std::size_t z=0;z<=j;++z) {
            auto dj=sums[j]/elapsed,dz=sums[z]/elapsed;
            auto v=(products[j*n+z]-dj*time_sums[z]-dz*time_sums[j]+dj*dz*dt2)
                    *seconds_per_year/elapsed;
            if(j==z) v=std::max(0.L,v);
            cov[j*n+z]=cov[z*n+j]=static_cast<double>(v);
        }
    return cov;
}

double forecast_vol(const std::vector<double>& w,const std::vector<double>& cov) {
    long double variance=0;
    for(std::size_t j=0;j<w.size();++j)
        for(std::size_t k=0;k<w.size();++k) variance+=w[j]*cov[j*w.size()+k]*w[k];
    return std::sqrt(std::max(0.L,variance));
}

// Two independent confirmation counters: repeated qualification for the
// lower and upper thresholds. Risk reduction is immediate; increases wait.
struct AdaptiveState {
    int level;
    std::size_t lower_checks=0,upper_checks=0;
    explicit AdaptiveState(bool initially_exposed):level(initially_exposed?2:0) {}
    bool update(double participation,const PortfolioConfig& g) {
        const bool lower=participation+1e-12>=g.breadth;
        const bool upper=participation+1e-12>=g.on_breadth;
        lower_checks=lower?std::min(g.confirm,lower_checks+1):0;
        upper_checks=upper?std::min(g.confirm,upper_checks+1):0;
        int previous=level,desired=upper?2:lower?1:0;
        if(desired<level) level=desired;
        else if(desired>level) {
            if(upper_checks>=g.confirm) level=2;
            else if(lower_checks>=g.confirm && level==0) level=1;
        }
        return previous!=level;
    }
};

// Schmitt-style gate with independent consecutive entry and exit counts.
struct HysteresisState {
    bool open=false;
    std::size_t count=0;
    bool update(double participation,const PortfolioConfig& g) {
        bool qualifies=open?participation<=g.exit_breadth+1e-12:
                            participation+1e-12>=g.entry_breadth;
        if(!qualifies) { count=0; return false; }
        if(++count<(open?g.exit_confirm:g.entry_confirm)) return false;
        open=!open;
        count=0;
        return true;
    }
};

// Both SMA and momentum must be positive. Bearish assets contribute zero.
double trend_strength(double price,long double sma,double past,double threshold) {
    long double gap=std::min(price/sma-1.,static_cast<long double>(price)/past-1.);
    return static_cast<double>(std::clamp(gap/threshold,0.L,1.L));
}

struct CaptureMetrics {
    long double up=0,down=0;
    void observe(double nav,double previous,int direction) {
        double r=std::log(nav)-std::log(previous);
        if(direction>0) up+=r;
        else if(direction<0) down+=r;
    }
};

struct SharedPortfolio {
    Ledger ledger;
    RiskMetrics risk;
    std::vector<double> positions;
    std::int64_t cash_seconds=0;
    std::size_t exits=0,entries=0,rejected=0;
    SharedPortfolio(const std::string& name,double capital,double w,std::size_t n,std::int64_t t)
        :ledger(name,capital,w),risk(t,capital,w),positions(n,capital*w/n) { sync(); }
    void sync() { ledger.risky=std::accumulate(positions.begin(),positions.end(),0.); }
    bool all_cash() const { return ledger.risky==0; }
    void mark(const CommonQuote& prev,const CommonQuote& next,double apy) {
        auto dt=next.seconds-prev.seconds;
        if(all_cash()) cash_seconds+=dt;
        for(std::size_t j=0;j<positions.size();++j) positions[j]*=next.prices[j]/prev.prices[j];
        ledger.cash*=std::pow(1+apy,dt/seconds_per_year);
        sync();
        if(!std::isfinite(ledger.nav()) || ledger.nav()<=0) throw std::runtime_error("Invalid shared NAV");
    }
    void sample(std::int64_t time,bool was_cash) {
        if(was_cash && !all_cash()) ++entries;
        if(!was_cash && all_cash()) ++exits;
        ledger.sample();
        risk.observe(time,ledger.nav(),ledger.risky/ledger.nav());
    }
    // Individual leg targets use total pre-leg NAV and solve for fees.
    // Sales precede purchases, never spend other risky assets as cash.
    Trade trade(std::size_t j,double w,const Config& c,double buy_max_cost) {
        auto nav=ledger.nav();
        double old=positions[j],deviation=old-w*nav;
        bool sell=deviation>0;
        if((w!=0 && std::abs(deviation)<=1e-12*nav) || (w==0 && old==0)) return {};
        double notional=sell?(deviation+w*c.fixed)/(1-w*c.fee):
                             (-deviation-w*c.fixed)/(1+w*c.fee);
        if(sell) notional=std::min(old,notional);
        else notional=std::min(notional,(ledger.cash-c.fixed)/(1+c.fee));
        double fee=notional*c.fee+c.fixed;
        double cash=ledger.cash+(sell?notional:-notional)-fee;
        double holding=old+(sell?-notional:notional);
        if(cash<0 && cash>=-1e-14*nav) cash=0;
        if(notional<=0 || notional<c.min_trade || fee>=nav || fee/notional>c.max_cost || (!sell && fee/notional>buy_max_cost) ||
           cash<0 || holding<0 || std::abs(holding/(nav-fee)-w)>=std::abs(deviation/nav)) {
            ++rejected;
            return {};
        }
        positions[j]=holding; ledger.cash=cash; sync();
        ++ledger.trades; ledger.fees+=fee; ledger.turnover+=notional;
        return {notional,fee,sell};
    }
};

int portfolio(int argc,char** argv) {
    if(argc==3 && std::string(argv[2])=="--help") { portfolio_usage(); return 0; }
    auto g=parse_portfolio(argc,argv);
    const auto& c=g.account;
    auto q=common_quotes(g);
    auto warmup=std::max({g.lookback,g.momentum,g.volatility})+1;
    auto index=[&](const std::string& date) {
        auto t=timestamp(date);
        auto it=std::lower_bound(q.begin(),q.end(),t,
                [](const CommonQuote& a,std::int64_t b){return a.seconds<b;});
        if(it==q.end() || it->seconds!=t)
            throw std::runtime_error("Evaluation date must match an exact common close: "+date);
        return static_cast<std::size_t>(it-q.begin());
    };
    if(q.size()<2) throw std::runtime_error("Not enough common quotes");
    auto start=g.start.empty()?warmup:index(g.start),last=g.end.empty()?q.size()-1:index(g.end);
    if(start<warmup || start>=last) throw std::runtime_error("Not enough common warm-up or evaluation intervals");
    for(const auto& change:g.profile_changes)
        if(change.first<=q[start].seconds) throw std::runtime_error("Profile change must follow session start");
    if(!g.shock_at.empty()) {
        auto shock=index(g.shock_at);
        if(shock<=start || shock>last) throw std::runtime_error("Shock must fall inside evaluation after start");
        for(std::size_t i=shock;i<=last;++i)
            for(auto& price:q[i].prices) price*=1-g.shock_fraction;
    }
    auto n=g.assets.size(),universe=n+g.observers.size();
    std::vector<bool> active(universe);
    std::size_t signal_count=0;
    for(std::size_t j=0;j<universe;++j) {
        const auto& name=j<n?g.assets[j].first:g.observers[j-n].first;
        active[j]=(g.all_signals || j<n) &&
            std::find(g.excluded_signals.begin(),g.excluded_signals.end(),name)==g.excluded_signals.end();
        if(active[j]) ++signal_count;
    }
    std::vector<std::vector<double>> logs(last+1,std::vector<double>(n));
    std::vector<std::vector<long double>> sums(universe,std::vector<long double>(last+2));
    for(std::size_t i=0;i<=last;++i)
        for(std::size_t j=0;j<universe;++j) {
            sums[j][i+1]=sums[j][i]+q[i].prices[j];
            if(i && j<n) logs[i][j]=std::log(q[i].prices[j])-std::log(q[i-1].prices[j]);
        }
    // Causal filters initialized from the earliest aligned quote (or first
    // valid lagged return). Each observation is consumed exactly once.
    std::vector<std::vector<long double>> ema,filtered_momentum;
    if(g.exponential_ma) ema.assign(universe,std::vector<long double>(last+1));
    if(g.momentum_filter>1) filtered_momentum.assign(universe,std::vector<long double>(last+1));
    const long double ma_alpha=2.L/(g.lookback+1.L),momentum_alpha=2.L/(g.momentum_filter+1.L);
    for(std::size_t j=0;j<universe;++j) {
        if(g.exponential_ma) {
            ema[j][0]=q[0].prices[j];
            for(std::size_t i=1;i<=last;++i)
                ema[j][i]=ema[j][i-1]+ma_alpha*(q[i].prices[j]-ema[j][i-1]);
        }
        if(g.momentum_filter>1)
            for(std::size_t i=g.momentum;i<=last;++i) {
                auto raw=static_cast<long double>(q[i].prices[j])/q[i-g.momentum].prices[j]-1;
                filtered_momentum[j][i]=i==g.momentum?raw:
                    filtered_momentum[j][i-1]+momentum_alpha*(raw-filtered_momentum[j][i-1]);
            }
    }
    std::vector<SharedPortfolio> accounts;
    for(const char* name:{"trend_vol","cash_exit","breadth_exit","fixed_band","buy_hold"})
        accounts.emplace_back(name,c.capital,c.weight,n,q[start].seconds);
    accounts.emplace_back("cash",c.capital,0,n,q[start].seconds);
    accounts.emplace_back("risky_asset",c.capital,1,n,q[start].seconds);
    for(const char* name:{"gated_band","adaptive_band","adaptive_vol"})
        accounts.emplace_back(name,c.capital,c.weight,n,q[start].seconds);
    if(g.controllers)
        for(const char* name:{"adaptive_vol_cash","hysteresis_vol","strength_vol","strength_adaptive"})
            accounts.emplace_back(name,c.capital,0,n,q[start].seconds);
    const auto protection_start=accounts.size();
    if(g.protection) {
        for(const char* name:{"capital_floor","trailing_floor","drawdown_control","recovery_control"})
            accounts.emplace_back(!g.individual.empty() && std::string(name)=="trailing_floor"?"individual":name,
                                  c.capital,0,n,q[start].seconds);
        for(int p:{20,40}) accounts.emplace_back("periodic_"+std::to_string(p),c.capital,p/100.,n,q[start].seconds);
    }
    const auto individual_index=protection_start+1;
    auto selected_profile=individual_profile(g.individual.empty()?"defensive":g.individual);
    std::size_t next_profile=0;
    const auto controller_end=accounts.size();
    std::vector<std::pair<std::size_t,double>> low_band;
    if(g.benchmarks) for(int percent:{10,20,30,40}) {
        auto w=percent/100.;
        accounts.emplace_back("hold_"+std::to_string(percent),c.capital,w,n,q[start].seconds);
        low_band.emplace_back(accounts.size(),w);
        accounts.emplace_back("band_"+std::to_string(percent),c.capital,w,n,q[start].seconds);
    }
    // Keep existing strategies in their original order.
    constexpr std::size_t risky_index=6;
    std::vector<std::size_t> dynamic{0,1,2,7,8,9};
    std::vector<std::size_t> trading{0,1,2,3,7,8,9};
    if(g.controllers) for(std::size_t j=10;j<controller_end;++j) {
        dynamic.push_back(j); trading.push_back(j);
    }
    for(const auto& b:low_band) trading.push_back(b.first);
    std::vector<CaptureMetrics> capture(accounts.size());
    auto equity=report_stream(g.equity),journal=report_stream(g.journal),correlations=report_stream(g.correlations);
    auto diagnostics=report_stream(g.diagnostics);
    if(diagnostics.is_open()) {
        diagnostics<<"timestamp,seconds,cash_nav,risky_asset_nav";
        for(std::size_t j=10;j<controller_end;++j) {
            const auto& name=accounts[j].ledger.name;
            diagnostics<<','<<name<<"_nav,"<<name<<"_exposed,"<<name<<"_trades,"<<name<<"_fees,"<<name<<"_risky_pct";
        }
        diagnostics<<'\n'<<std::setprecision(17);
    }
    if(equity.is_open()) {
        equity<<"timestamp,signal_timestamp,bullish_breadth_pct,breadth_gate_open";
        for(std::size_t j=0;j<3;++j) equity<<','<<accounts[j].ledger.name<<"_forecast_vol_pct";
        for(std::size_t j=0;j<3;++j) equity<<','<<accounts[j].ledger.name<<"_target_risky_pct";
        for(const auto& a:accounts) {
            equity<<','<<a.ledger.name<<"_nav,"<<a.ledger.name<<"_cash,"<<a.ledger.name<<"_risky_pct";
            for(const auto& asset:g.assets) equity<<','<<a.ledger.name<<'_'<<asset.first<<"_weight_pct";
        }
        equity<<",adaptive_regime";
        for(std::size_t j=3;j<dynamic.size();++j)
            equity<<','<<accounts[dynamic[j]].ledger.name<<"_forecast_vol_pct,"
                  <<accounts[dynamic[j]].ledger.name<<"_target_risky_pct";
        if(g.controllers) equity<<",cash_start_regime,hysteresis_open,trend_strength_pct,adaptive_vol_cap_pct";
        if(!g.observers.empty()) equity<<",held_breadth_pct,observatory_breadth_pct";
        if(!g.individual.empty()) equity<<",individual_profile,individual_execution_skipped";
        equity<<'\n';
    }
    if(journal.is_open())
        journal<<"timestamp,signal_timestamp,strategy,asset,side,price,notional,fee,asset_units_after,cash_after,nav_before,nav_after,target_weight_pct\n";
    if(correlations.is_open())
        correlations<<"timestamp,signal_timestamp,asset_a,asset_b,annual_covariance,correlation\n";
    bool gate=true;
    std::size_t confirmed=0;
    double breadth=0,held_breadth=0,all_breadth=0;
    std::vector<double> forecasts(dynamic.size()),target_totals(dynamic.size());
    AdaptiveState state(c.weight>0),cash_state(false);
    HysteresisState hysteresis;
    double strength=0,adaptive_cap=g.target_vol,recovery_target=0;
    // Targets use the previous sampled NAV and high-water mark, not the execution close.
    auto floor_cap=[&](const SharedPortfolio& a,double floor) {
        return g.floor_multiplier*std::max(0.,1-floor/a.ledger.previous);
    };
    auto drawdown_cap=[&](const SharedPortfolio& a) {
        return std::clamp(1-(1-a.ledger.previous/a.ledger.peak)/g.drawdown_limit,0.,1.);
    };
    bool skipped_individual=false;
    auto record=[&](std::size_t i,bool check) {
        if(diagnostics.is_open()) {
            diagnostics<<q[i].date<<','<<q[i].seconds<<','<<accounts[5].ledger.nav()<<','<<accounts[6].ledger.nav();
            for(std::size_t j=10;j<controller_end;++j) {
                const auto& a=accounts[j];
                diagnostics<<','<<a.ledger.nav()<<','<<!a.all_cash()<<','<<a.ledger.trades<<','<<a.ledger.fees
                           <<','<<100*a.ledger.risky/a.ledger.nav();
            }
            diagnostics<<'\n';
        }
        if(!equity.is_open()) return;
        equity<<q[i].date<<',';
        if(check) {
            equity<<q[i-1].date<<','<<100*breadth<<','<<gate;
            for(std::size_t j=0;j<3;++j) equity<<','<<100*forecasts[j];
            for(std::size_t j=0;j<3;++j) equity<<','<<100*target_totals[j];
        } else equity<<",,,,,,,,";
        for(auto& a:accounts) {
            auto nav=a.ledger.nav();
            equity<<','<<nav<<','<<a.ledger.cash<<','<<100*a.ledger.risky/nav;
            for(double p:a.positions) equity<<','<<100*p/nav;
        }
        if(check) {
            equity<<','<<(state.level==2?"risk_on":state.level==1?"risk_off":"cash");
            for(std::size_t j=3;j<dynamic.size();++j)
                equity<<','<<100*forecasts[j]<<','<<100*target_totals[j];
        } else for(std::size_t j=0;j<1+2*(dynamic.size()-3);++j) equity<<',';
        if(g.controllers) {
            if(check) equity<<','<<cash_state.level<<','<<hysteresis.open<<','<<100*strength<<','<<100*adaptive_cap;
            else equity<<",,,,";
        }
        if(!g.observers.empty()) {
            if(check) equity<<','<<100*held_breadth<<','<<100*all_breadth;
            else equity<<",,";
        }
        if(!g.individual.empty()) equity<<','<<selected_profile.name<<','<<skipped_individual;
        equity<<'\n';
    };
    record(start,false);
    std::vector<double> fixed(n,c.weight/n);
    struct PendingTarget {
        std::size_t account,due,signal;
        std::vector<double> weights;
        bool force,protection_limited;
    };
    std::deque<PendingTarget> pending;
    for(std::size_t i=start+1;i<=last;++i) {
        std::vector<bool> was_cash;
        for(auto& a:accounts) { was_cash.push_back(a.all_cash()); a.mark(q[i-1],q[i],c.apy); }
        skipped_individual=false;
        bool profile_changed=false;
        bool check=(i-start-1)%c.step==0;
        if(check) {
            auto k=i-1;
            while(next_profile<g.profile_changes.size() && g.profile_changes[next_profile].first<=q[k].seconds) {
                profile_changed|=selected_profile.name!=g.profile_changes[next_profile].second.name;
                selected_profile=g.profile_changes[next_profile++].second;
            }
            auto cov=portfolio_covariance(q,logs,k,g.volatility);
            std::vector<double> normal(n),exit(n);
            std::size_t bullish=0,held_bullish=0,active_bullish=0;
            strength=0;
            for(std::size_t j=0;j<universe;++j) {
                auto sma=(sums[j][k+1]-sums[j][k+1-g.lookback])/g.lookback;
                auto average=g.exponential_ma?ema[j][k]:sma;
                bool rising=g.momentum_filter==1?q[k].prices[j]>q[k-g.momentum].prices[j]:
                                                 filtered_momentum[j][k]>0;
                bool up=q[k].prices[j]>average && rising;
                if(up) { ++bullish; if(j<n) ++held_bullish; if(active[j]) ++active_bullish; }
                if(g.controllers && active[j]) {
                    double score;
                    if(g.momentum_filter==1)
                        score=trend_strength(q[k].prices[j],average,q[k-g.momentum].prices[j],g.strong_trend);
                    else {
                        auto gap=std::min(q[k].prices[j]/average-1.L,filtered_momentum[j][k]);
                        score=static_cast<double>(std::clamp(gap/g.strong_trend,0.L,1.L));
                    }
                    strength+=score/signal_count;
                }
                if(j<n) {
                    normal[j]=(up?g.risk_on:g.risk_off)/n;
                    exit[j]=up?g.risk_on/n:0;
                }
            }
            held_breadth=static_cast<double>(held_bullish)/n;
            all_breadth=static_cast<double>(bullish)/universe;
            breadth=static_cast<double>(active_bullish)/signal_count;
            if(breadth+1e-12<g.breadth) { gate=false; confirmed=0; }
            else if(!gate && ++confirmed>=g.confirm) { gate=true; confirmed=0; }
            auto cap_at=[&](std::vector<double> w,double cap) {
                double v=forecast_vol(w,cov);
                if(v>cap) for(auto& x:w) x*=cap/v;
                return w;
            };
            auto capped=[&](std::vector<double> w) { return cap_at(std::move(w),g.target_vol); };
            bool changed=state.update(breadth,g);
            double budget=state.level==2?g.risk_on:state.level==1?g.risk_off:0;
            std::vector<double> adaptive(n,budget/n),gated(n,gate?g.risk_on/n:0);
            std::vector<std::vector<double>> targets{capped(normal),capped(exit),
                    gate?capped(exit):std::vector<double>(n),fixed,gated,adaptive,capped(adaptive)};
            bool cash_changed=false,hysteresis_changed=false;
            if(g.controllers) {
                cash_changed=cash_state.update(breadth,g);
                hysteresis_changed=hysteresis.update(breadth,g);
                double cash_budget=cash_state.level==2?g.risk_on:cash_state.level==1?g.risk_off:0;
                double strength_budget=g.risk_off+(g.risk_on-g.risk_off)*strength;
                adaptive_cap=g.target_vol+(g.strong_vol-g.target_vol)*strength;
                targets.push_back(capped(std::vector<double>(n,cash_budget/n)));
                targets.push_back(capped(std::vector<double>(n,hysteresis.open?g.risk_on/n:0)));
                std::vector<double> strength_weights(n,hysteresis.open?strength_budget/n:0);
                targets.push_back(capped(strength_weights));
                targets.push_back(cap_at(strength_weights,adaptive_cap));
            }
            if(g.protection) {
                const auto base=capped(std::vector<double>(n,hysteresis.open?g.risk_on/n:0));
                double budget=std::accumulate(base.begin(),base.end(),0.);
                auto protected_weights=[&](double cap) {
                    auto w=base;
                    if(budget>cap) for(auto& x:w) x*=cap/budget;
                    return w;
                };
                targets.push_back(protected_weights(floor_cap(accounts[protection_start],g.floor_fraction*c.capital)));
                const auto& individual=accounts[individual_index].ledger;
                double trailing_cap=g.individual.empty()?floor_cap(accounts[individual_index],g.floor_fraction*individual.peak):
                    selected_profile.balanced?budget*std::clamp(1-(1-individual.previous/individual.peak)/.15,0.,1.):
                    selected_profile.multiplier*std::max(0.,1-selected_profile.floor*individual.peak/individual.previous);
                targets.push_back(protected_weights(trailing_cap));
                targets.push_back(protected_weights(budget*drawdown_cap(accounts[protection_start+2])));
                double desired=budget*drawdown_cap(accounts[protection_start+3]);
                recovery_target=std::min(desired,recovery_target+g.recovery_increment);
                targets.push_back(protected_weights(recovery_target));
                targets.emplace_back(n,.20/n);
                targets.emplace_back(n,.40/n);
            }
            for(std::size_t j=0;j<dynamic.size();++j) {
                auto t=j<3?j:j+1;
                forecasts[j]=forecast_vol(targets[t],cov);
                target_totals[j]=std::accumulate(targets[t].begin(),targets[t].end(),0.);
            }
            for(const auto& b:low_band) targets.emplace_back(n,b.second/n);
            if(correlations.is_open())
                for(std::size_t j=0;j<n;++j) for(std::size_t z=j;z<n;++z) {
                    double denom=std::sqrt(cov[j*n+j]*cov[z*n+z]);
                    correlations<<q[i].date<<','<<q[k].date<<','<<g.assets[j].first<<','<<g.assets[z].first
                                <<','<<cov[j*n+z]<<',';
                    if(denom>1e-20) correlations<<std::clamp(cov[j*n+z]/denom,-1.,1.);
                    correlations<<'\n';
                }
            for(std::size_t tidx=0;tidx<targets.size();++tidx) {
                auto aidx=trading[tidx];
                const auto& target=targets[tidx];
                bool protected_account=g.protection && aidx>=protection_start && aidx<protection_start+4;
                bool periodic=g.protection && aidx>=protection_start+4 && aidx<controller_end;
                if(periodic && ((i-start-1)/c.step+1)%g.periodic_checks!=0) continue;
                bool protection_limited=protected_account &&
                    std::accumulate(target.begin(),target.end(),0.)+1e-12 <
                    std::accumulate(targets[8].begin(),targets[8].end(),0.);
                bool force=periodic || (protected_account && hysteresis_changed) || (aidx<protection_start && ((aidx>=7 && i==start+1) ||
                           (aidx>=8 && aidx<=9 && changed) ||
                           (aidx==10 && cash_changed) || (aidx>=11 && hysteresis_changed)));
                if(!g.individual.empty() && aidx==individual_index) {
                    force=force || profile_changed;
                    if(std::any_of(g.individual_skips.begin(),g.individual_skips.end(),[&](const auto& range) {
                        return range.first<=q[i].seconds && q[i].seconds<=range.second;
                    })) { skipped_individual=true; continue; }
                }
                pending.push_back({aidx,i+g.execution_delay,
                    periodic || aidx==3 || aidx>=controller_end?i:k,
                    target,force,protection_limited});
            }
        }
        // Target weights and flags are frozen at decision time; the execution
        // engine uses current holdings and prices. No stale future closes.
        while(!pending.empty() && pending.front().due==i) {
                auto order=std::move(pending.front());
                pending.pop_front();
                auto& a=accounts[order.account];
                const auto& target=order.weights;
                auto nav=a.ledger.nav();
                std::vector<bool> selected(n);
                for(std::size_t j=0;j<n;++j) {
                    double actual=a.positions[j]/nav;
                    selected[j]=order.force || (order.protection_limited && actual>target[j]+1e-12) ||
                        (target[j]==0 && a.positions[j]>0) ||
                        (target[j]>0 && a.positions[j]==0) ||
                        std::abs(actual-target[j])+1e-12>=g.band;
                }
                // Recheck the side against current NAV after prior legs.
                for(bool sell:{true,false}) for(std::size_t j=0;j<n;++j) {
                    double before=a.ledger.nav(),deviation=a.positions[j]-target[j]*before;
                    if(!selected[j] || (deviation>0)!=sell || deviation==0) continue;
                    auto t=a.trade(j,target[j],c,g.buy_max_cost);
                    if(journal.is_open() && t.amount>0)
                        journal<<q[i].date<<','<<q[order.signal].date<<','<<a.ledger.name<<','
                               <<g.assets[j].first<<','<<(t.sell?"sell":"buy")<<','<<q[i].prices[j]<<','
                               <<t.amount<<','<<t.fee<<','<<a.positions[j]/q[i].prices[j]<<','
                               <<a.ledger.cash<<','<<before<<','<<a.ledger.nav()<<','<<100*target[j]<<'\n';
                }
        }
        auto& market=accounts[risky_index].ledger;
        int direction=(market.nav()>market.previous)-(market.nav()<market.previous);
        for(std::size_t j=0;j<accounts.size();++j) {
            auto& a=accounts[j];
            capture[j].observe(a.ledger.nav(),a.ledger.previous,direction);
            a.sample(q[i].seconds,was_cash[j]);
        }
        record(i,check);
    }
    for(auto* out:{&equity,&journal,&correlations,&diagnostics})
        if(out->is_open()) {out->flush(); if(!*out) throw std::runtime_error("Portfolio report write failed");}
    double years=(q[last].seconds-q[start].seconds)/seconds_per_year;
    auto summary=[&](std::ostream& out) {
        out<<"strategy,start,end,assets,initial_usd,final_usd,return_pct,cagr_pct,max_drawdown_pct,calmar,"
              "trades,turnover_usd,fees_usd,final_cash,final_risky_pct,full_cash_time_pct,full_cash_exits,full_cash_entries,rejected_legs,"
              "realized_vol_pct,sortino_rf0,max_underwater_days,max_drawdown_recovery_days,mean_risky_weight_pct,"
              "up_capture_pct,down_capture_pct\n"
           <<std::fixed<<std::setprecision(10);
        for(std::size_t j=0;j<accounts.size();++j) {
            const auto& a=accounts[j];
            const auto& l=a.ledger;
            auto cagr=std::expm1(std::log(l.nav()/c.capital)/years)*100;
            out<<l.name<<','<<q[start].date<<','<<q[last].date<<','<<n<<','<<c.capital<<','<<l.nav()
               <<','<<100*(l.nav()/c.capital-1)<<',';
            if(std::isfinite(cagr)) out<<cagr;
            out<<','<<100*l.drawdown<<',';
            if(l.drawdown>0 && std::isfinite(cagr) && std::isfinite(cagr/(100*l.drawdown)))
                out<<cagr/(100*l.drawdown);
            out<<','<<l.trades<<','<<l.turnover<<','<<l.fees<<','<<l.cash<<','<<100*l.risky/l.nav()
               <<','<<100*a.cash_seconds/a.risk.elapsed()<<','<<a.exits<<','<<a.entries<<','<<a.rejected;
            a.risk.print(out);
            out<<',';
            if(capture[risky_index].up>0) out<<100*capture[j].up/capture[risky_index].up;
            out<<',';
            if(capture[risky_index].down<0) out<<100*capture[j].down/capture[risky_index].down;
            out<<'\n';
        }
    };
    summary(std::cout);
    write_report(c.output,summary);
    std::cerr<<"Portfolio evaluation: "<<q[start].date<<" to "<<q[last].date
             <<" | "<<last-start<<" common intervals | "<<n<<" held assets | "<<signal_count<<" signal assets\n";
    return 0;
}
