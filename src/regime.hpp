#pragma once
#include "risk_metrics.hpp"

// Fixed, causal rules: indicators use the preceding close, execution uses
// the current close. No parameter fitting or future data is required.
struct RegimeConfig {
    Config account;
    std::size_t lookback=4800, momentum=2160, volatility=720;
    double risk_on=.8,risk_off=.2,target_vol=.30,band=.05;
    std::string start,end,equity,journal;
    RegimeConfig() { account.weight=.55; account.step=24; }
};

RegimeConfig parse_regime(int argc,char** argv) {
    RegimeConfig g;
    auto& c=g.account;
    c.path=argv[2];
    for(int i=3;i<argc;++i) {
        std::string k=argv[i];
        if(++i>=argc) throw std::runtime_error("Missing value for "+k);
        std::string v=argv[i];
        if(k=="--lookback") g.lookback=positive_integer(v,1000000000);
        else if(k=="--momentum") g.momentum=positive_integer(v,1000000000);
        else if(k=="--vol-window") g.volatility=positive_integer(v,1000000000);
        else if(k=="--step") c.step=positive_integer(v,1000000000);
        else if(k=="--risk-on") g.risk_on=number(v)/100;
        else if(k=="--risk-off") g.risk_off=number(v)/100;
        else if(k=="--target-vol") g.target_vol=number(v)/100;
        else if(k=="--band") g.band=number(v)/100;
        else if(k=="--weight") c.weight=number(v)/100;
        else if(k=="--start") g.start=v;
        else if(k=="--end") g.end=v;
        else if(k=="--equity") g.equity=v;
        else if(k=="--trades") g.journal=v;
        else if(k=="--output") c.output=v;
        else if(k=="--capital") c.capital=number(v);
        else if(k=="--fee-bps") c.fee=number(v)/10000;
        else if(k=="--fixed-fee") c.fixed=number(v);
        else if(k=="--cash-apy") c.apy=number(v)/100;
        else if(k=="--min-trade") c.min_trade=number(v);
        else if(k=="--max-cost-bps") c.max_cost=number(v)/10000;
        else throw std::runtime_error("Unknown regime option: "+k);
    }
    if(c.capital<=0 || c.weight<0 || c.weight>1 || c.fee<0 || c.fee>=1 ||
       c.fixed<0 || c.apy<=-1 || c.min_trade<0 || c.max_cost<0 ||
       g.risk_off<0 || g.risk_on>1 || g.risk_off>=g.risk_on ||
       g.target_vol<=0 || g.band<0 || g.band>=1)
        throw std::runtime_error("Regime parameter out of range");
    return g;
}

int regime(int argc,char** argv) {
    if(argc==3 && std::string(argv[2])=="--help") { usage(); return 0; }
    if(argc<3) throw std::runtime_error("Usage: rebalancium regime CSV [options]");
    auto g=parse_regime(argc,argv);
    const auto& c=g.account;
    std::vector<std::string> paths{c.path,c.output,g.equity,g.journal};
    for(std::size_t i=0;i<paths.size();++i)
        for(std::size_t j=i+1;j<paths.size();++j)
            if(same_file(paths[i],paths[j]))
                throw std::runtime_error("Input and report files must be distinct");
    auto q=read_csv(c.path);
    // Warm up all indicators over the same preceding history.
    auto warmup=std::max({g.lookback,g.momentum,g.volatility})+1;
    auto index=[&](const std::string& date) {
        auto t=timestamp(date);
        auto it=std::lower_bound(q.begin(),q.end(),t,
            [](const Quote& a,std::int64_t b){return a.seconds<b;});
        if(it==q.end() || it->seconds!=t)
            throw std::runtime_error("Evaluation date must match an input close: "+date);
        return static_cast<std::size_t>(it-q.begin());
    };
    auto start=g.start.empty()?warmup:index(g.start);
    auto last=g.end.empty()?q.size()-1:index(g.end);
    if(start<warmup || start>=last)
        throw std::runtime_error("Not enough warm-up history or evaluation intervals");
    // Rolling prefix sums for SMA and time-normalized RMS log volatility.
    std::vector<long double> sums(q.size()+1),squares(q.size());
    std::vector<double> ema(q.size());
    long double alpha=2.L/(g.lookback+1);
    ema[0]=q[0].price;
    for(std::size_t i=0;i<=last;++i) {
        sums[i+1]=sums[i]+q[i].price;
        if(i) {
            double r=std::log(q[i].price)-std::log(q[i-1].price);
            squares[i]=squares[i-1]+r*r;
            ema[i]=static_cast<double>(alpha*q[i].price+(1-alpha)*ema[i-1]);
        }
    }
    std::vector<Ledger> accounts;
    for(const char* name:{"sma","ema","momentum","trend_combo","trend_vol","fixed_band","buy_hold"})
        accounts.emplace_back(name,c.capital,c.weight);
    accounts.emplace_back("cash",c.capital,0);
    accounts.emplace_back("risky_asset",c.capital,1);
    std::vector<RiskMetrics> risk;
    for(const auto& a:accounts)
        risk.emplace_back(q[start].seconds,a.nav(),a.risky/a.nav());
    constexpr std::size_t adaptive=5;
    std::vector<double> target(adaptive,c.weight),applied(adaptive,c.weight);
    auto equity=report_stream(g.equity),journal=report_stream(g.journal);
    if(equity.is_open()) {
        equity<<"timestamp,price,signal_timestamp,sma,ema,momentum_pct,volatility_pct";
        for(std::size_t j=0;j<adaptive;++j) equity<<','<<accounts[j].name<<"_target_pct";
        for(const auto& a:accounts) equity<<','<<a.name<<"_nav";
        equity<<'\n';
    }
    if(journal.is_open())
        journal<<"timestamp,signal_timestamp,strategy,side,price,notional,fee,nav_before,nav_after,weight_before_pct,weight_after_pct,target_weight_pct\n";
    auto execute=[&](std::size_t j,std::size_t i,double w,bool switching) {
        auto& a=accounts[j];
        auto before=a.nav(),old=a.risky/before;
        if(std::abs(old-w)<=1e-12) return true;
        auto t=rebalance_trade(a.risky,a.cash,w,c);
        if(t.amount<=0) return false;
        ++a.trades; a.fees+=t.fee; a.turnover+=t.amount;
        if(switching) ++a.switches;
        if(journal.is_open())
            journal<<q[i].date<<','<<(switching?q[i-1].date:q[i].date)<<','<<a.name
                   <<','<<(t.sell?"sell":"buy")<<','<<q[i].price<<','<<t.amount<<','<<t.fee
                   <<','<<before<<','<<a.nav()<<','<<100*old<<','<<100*a.risky/a.nav()<<','<<100*w<<'\n';
        return true;
    };
    auto record=[&](std::size_t i,bool signal,double sma,double e,double mom,double vol) {
        if(!equity.is_open()) return;
        equity<<q[i].date<<','<<q[i].price<<',';
        if(signal) equity<<q[i-1].date<<','<<sma<<','<<e<<','<<100*mom<<','<<100*vol;
        else equity<<",,,,";
        for(double w:target) equity<<','<<100*w;
        for(const auto& a:accounts) equity<<','<<a.nav();
        equity<<'\n';
    };
    record(start,false,0,0,0,0);
    auto interval=q[start+1].seconds-q[start].seconds;
    bool regular=true;
    for(std::size_t i=start+1;i<=last;++i) {
        auto dt=q[i].seconds-q[i-1].seconds;
        if(dt!=interval) regular=false;
        for(auto& a:accounts)
            a.mark(q[i].price/q[i-1].price,std::pow(1+c.apy,dt/seconds_per_year));
        bool check=(i-start-1)%c.step==0;
        double sma=0,e=0,mom=0,vol=0;
        if(check) {
            auto k=i-1;
            sma=static_cast<double>((sums[k+1]-sums[k+1-g.lookback])/g.lookback);
            e=ema[k];
            mom=q[k].price/q[k-g.momentum].price-1;
            vol=std::sqrt(static_cast<double>(std::max(0.L,squares[k]-squares[k-g.volatility])
                 *seconds_per_year/(q[k].seconds-q[k-g.volatility].seconds)));
            bool up_sma=q[k].price>sma,up_ema=q[k].price>e,up_mom=mom>0;
            target[0]=up_sma?g.risk_on:g.risk_off;
            target[1]=up_ema?g.risk_on:g.risk_off;
            target[2]=up_mom?g.risk_on:g.risk_off;
            target[3]=up_sma && up_mom?g.risk_on:g.risk_off;
            // Exposure cap, never leverage. Applied only on a material target
            // change to avoid trading every small volatility fluctuation.
            target[4]=vol>0?std::min(target[3],g.target_vol/vol):target[3];
            for(std::size_t j=0;j<adaptive;++j) {
                double threshold=j==4?g.band:0;
                double change=std::abs(target[j]-applied[j]);
                if(change>1e-12 && change+1e-12>=threshold && execute(j,i,target[j],true))
                    applied[j]=target[j];
            }
            auto& fixed=accounts[adaptive];
            if(std::abs(fixed.risky/fixed.nav()-c.weight)+1e-12>=g.band)
                execute(adaptive,i,c.weight,false);
        }
        for(std::size_t j=0;j<accounts.size();++j) {
            auto& a=accounts[j];
            a.sample();
            risk[j].observe(q[i].seconds,a.nav(),a.risky/a.nav());
        }
        record(i,check,sma,e,mom,vol);
    }
    for(auto* out:{&equity,&journal})
        if(out->is_open()) {out->flush(); if(!*out) throw std::runtime_error("Regime report write failed");}
    double years=(q[last].seconds-q[start].seconds)/seconds_per_year;
    auto summary=[&](std::ostream& out){
        out<<"strategy,start,end,initial_usd,final_usd,return_pct,cagr_pct,max_drawdown_pct,calmar,sharpe_rf0,"
             "trades,allocation_changes,turnover_usd,fees_usd,final_risky_units,final_cash,"
             "realized_vol_pct,sortino_rf0,max_underwater_days,max_drawdown_recovery_days,mean_risky_weight_pct\n"
           <<std::fixed<<std::setprecision(10);
        for(std::size_t j=0;j<accounts.size();++j) {
            const auto& a=accounts[j];
            double cagr=std::expm1(std::log(a.nav()/c.capital)/years)*100;
            out<<a.name<<','<<q[start].date<<','<<q[last].date<<','<<c.capital<<','<<a.nav()
               <<','<<100*(a.nav()/c.capital-1)<<',';
            if(std::isfinite(cagr)) out<<cagr;
            out<<','<<100*a.drawdown<<',';
            if(a.drawdown>0 && std::isfinite(cagr) && std::isfinite(cagr/(100*a.drawdown)))
                out<<cagr/(100*a.drawdown);
            out<<',';
            if(regular && a.n>1 && a.m2/(a.n-1)>1e-28)
                out<<a.mean/std::sqrt(a.m2/(a.n-1))*std::sqrt(seconds_per_year/interval);
            out<<','<<a.trades<<','<<a.switches<<','<<a.turnover<<','<<a.fees
               <<','<<a.risky/q[last].price<<','<<a.cash;
            risk[j].print(out);
            out<<'\n';
        }
    };
    summary(std::cout);
    write_report(c.output,summary);
    std::cerr<<"Regime evaluation: "<<q[start].date<<" to "<<q[last].date
             <<" | "<<last-start<<" intervals | check every "<<c.step<<" interval(s)\n";
    return 0;
}
