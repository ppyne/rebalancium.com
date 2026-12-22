#pragma once

// Included after the simulator definitions; no separate simulation engine.
struct GridConfig {
    Config account;
    std::vector<double> weights{20,30,40,50,60,70,80};
    std::vector<double> bands{0,1,2,3,5,7.5};
    std::vector<double> steps{1,4,12,24,72,168,720};
    double train_pct=70;
    std::size_t threads=std::max(1u,std::min(4u,std::thread::hardware_concurrency()));
    std::size_t top=20;
    std::size_t train_window=0,test_window=0;
    std::string summary,continuous,equity,journal;
    std::string rank="excess";
};
std::size_t positive_integer(const std::string& value, std::size_t max) {
    double n=number(value);
    if(n<1 || n>static_cast<double>(max) || std::floor(n)!=n)
        throw std::runtime_error("Invalid positive integer: "+value);
    return static_cast<std::size_t>(n);
}
std::vector<double> grid_values(const std::string& value) {
    std::vector<double> result;
    std::istringstream ss(value);
    std::string token;
    if(value.empty() || value.back()==',') throw std::runtime_error("Empty grid value");
    while(std::getline(ss,token,',')) {
        auto a=token.find(':');
        if(a==std::string::npos) result.push_back(number(token));
        else {
            auto b=token.find(':',a+1);
            if(b==std::string::npos || token.find(':',b+1)!=std::string::npos)
                throw std::runtime_error("Expected start:end:step");
            double first=number(token.substr(0,a)), last=number(token.substr(a+1,b-a-1)),
                   step=number(token.substr(b+1));
            if(step<=0 || last<first || (last-first)/step>10000)
                throw std::runtime_error("Invalid grid range");
            for(std::size_t i=0;i<=10000;++i) {
                double x=first+i*step;
                if(x>last+1e-10*std::max(1.,std::abs(last))) break;
                result.push_back(std::min(x,last));
            }
        }
        if(result.size()>10000) throw std::runtime_error("Grid axis exceeds 10000 entries");
    }
    std::sort(result.begin(),result.end());
    result.erase(std::unique(result.begin(),result.end(),[](double a,double b){
        return std::abs(a-b)<=1e-10*std::max({1.,std::abs(a),std::abs(b)});
    }),result.end());
    return result;
}
GridConfig parse_grid(int argc,char** argv,bool rolling=false) {
    GridConfig g;
    g.account.path=argv[2];
    if(rolling) g.top=1;
    for(int i=3;i<argc;++i) {
        std::string k=argv[i];
        if(++i>=argc) throw std::runtime_error("Missing value for "+k);
        std::string v=argv[i];
        if(k=="--weights") g.weights=grid_values(v);
        else if(k=="--bands") g.bands=grid_values(v);
        else if(k=="--steps") g.steps=grid_values(v);
        else if(k=="--train-pct" && !rolling) g.train_pct=number(v);
        else if(k=="--train-window" && rolling) g.train_window=positive_integer(v,1000000000);
        else if(k=="--test-window" && rolling) g.test_window=positive_integer(v,1000000000);
        else if(k=="--summary" && rolling) g.summary=v;
        else if(k=="--continuous" && rolling) g.continuous=v;
        else if(k=="--equity" && rolling) g.equity=v;
        else if(k=="--trades" && rolling) g.journal=v;
        else if(k=="--threads") g.threads=positive_integer(v,256);
        else if(k=="--top" && !rolling) g.top=positive_integer(v,100000);
        else if(k=="--rank") g.rank=v;
        else if(k=="--capital") g.account.capital=number(v);
        else if(k=="--fee-bps") g.account.fee=number(v)/10000;
        else if(k=="--fixed-fee") g.account.fixed=number(v);
        else if(k=="--cash-apy") g.account.apy=number(v)/100;
        else if(k=="--min-trade") g.account.min_trade=number(v);
        else if(k=="--max-cost-bps") g.account.max_cost=number(v)/10000;
        else if(k=="--output") g.account.output=v;
        else throw std::runtime_error("Unknown optimizer option: "+k);
    }
    if(rolling && (g.train_window==0 || g.test_window==0))
        throw std::runtime_error("Walk-forward requires --train-window and --test-window");
    auto& c=g.account;
    if(c.capital<=0 || c.fee<0 || c.fee>=1 || c.fixed<0 || c.apy<=-1 ||
       c.min_trade<0 || c.max_cost<0 || g.train_pct<=0 || g.train_pct>=100)
        throw std::runtime_error("Parameter out of range");
    if(g.rank!="excess" && g.rank!="return" && g.rank!="drawdown" && g.rank!="trades")
        throw std::runtime_error("Invalid rank metric");
    for(double w:g.weights) if(w<=0 || w>=100) throw std::runtime_error("Invalid weight");
    for(double b:g.bands) if(b<0 || b>=100) throw std::runtime_error("Invalid band");
    for(double s:g.steps) if(s<1 || s>1e9 || std::floor(s)!=s) throw std::runtime_error("Invalid step");
    if(g.weights.size()*g.bands.size()*static_cast<std::uint64_t>(g.steps.size())>100000)
        throw std::runtime_error("Grid exceeds 100000 candidates; narrow the axes");
    return g;
}
struct Candidate {
    double weight,band;
    std::size_t step, id, weight_index;
    Result train, validation;
    double train_hold=0,validation_hold=0;
};
template<class Work>
void parallel_for(std::size_t n,std::size_t threads,Work work) {
    std::atomic<std::size_t> next{0};
    std::atomic<bool> stop{false};
    std::exception_ptr error;
    std::mutex mutex;
    auto worker=[&] {
        try {
            while(!stop.load()) {
                auto i=next.fetch_add(1);
                if(i>=n) break;
                work(i);
            }
        } catch(...) {
            std::lock_guard<std::mutex> guard(mutex);
            if(!error) error=std::current_exception();
            stop=true;
        }
    };
    std::vector<std::thread> pool;
    try {
        for(std::size_t i=0;i<std::min(n,threads);++i) pool.emplace_back(worker);
    } catch(...) {
        stop=true;
        for(auto& t:pool) t.join();
        throw;
    }
    for(auto& t:pool) t.join();
    if(error) std::rethrow_exception(error);
}
// Fit on [begin, split], then evaluate the top training-ranked candidates
// on [split, end], where the indices are inclusive.
std::vector<Candidate> select_candidates(const std::vector<Quote>& q,
    const GridConfig& g,std::size_t begin,std::size_t split,std::size_t end) {
    std::vector<double> baseline(g.weights.size());
    for(std::size_t i=0;i<g.weights.size();++i)
        baseline[i]=simulate(q,g.account,"hold",g.weights[i]/100,false,2,begin,split+1).final;
    std::vector<Candidate> rows;
    for(std::size_t i=0;i<g.weights.size();++i)
        for(auto b:g.bands)
            for(auto s:g.steps) {
                Candidate r{};
                r.weight=g.weights[i]; r.band=b; r.step=static_cast<std::size_t>(s);
                r.id=rows.size(); r.weight_index=i; r.train_hold=baseline[i];
                rows.push_back(r);
            }
    std::cerr<<"Training: "<<q[begin].date<<" to "<<q[split].date
             <<" | Validation: "<<q[split].date<<" to "<<q[end].date
             <<" | "<<rows.size()<<" candidates | "<<std::min(rows.size(),g.threads)<<" workers\n";
    auto evaluate=[&](Candidate& r,std::size_t begin,std::size_t end) {
        Config c=g.account; c.step=r.step;
        return simulate(q,c,"",r.weight/100,r.band==0,r.band/100,begin,end);
    };
    parallel_for(rows.size(),g.threads,[&](std::size_t i) { rows[i].train=evaluate(rows[i],begin,split+1); });
    auto score=[&](const Candidate& r) {
        if(g.rank=="return") return r.train.final;
        if(g.rank=="drawdown") return -r.train.drawdown;
        if(g.rank=="trades") return -static_cast<double>(r.train.trades);
        return (r.train.final-r.train_hold)/g.account.capital;
    };
    std::sort(rows.begin(),rows.end(),[&](const Candidate& a,const Candidate& b) {
        double x=score(a),y=score(b);
        if(x!=y) return x>y;
        if(a.train.final!=b.train.final) return a.train.final>b.train.final;
        if(a.train.trades!=b.train.trades) return a.train.trades<b.train.trades;
        return a.id<b.id;
    });
    rows.resize(std::min(rows.size(),g.top));
    // Validation results cannot influence selection or ordering.
    parallel_for(rows.size(),g.threads,[&](std::size_t i) {
        auto& r=rows[i];
        r.validation=evaluate(r,split,end+1);
        r.validation_hold=simulate(q,g.account,"hold",r.weight/100,false,2,split,end+1).final;
    });
    return rows;
}
void print_metrics(std::ostream& out,const Result& x,double hold,double capital) {
    out<<','<<100*(x.final/capital-1)<<','<<100*(x.final-hold)/capital
       <<','<<100*x.drawdown<<','<<x.trades<<','<<x.fees;
}
constexpr const char* metrics_header=
    "train_return_pct,train_excess_pp,train_drawdown_pct,train_trades,train_fees_usd,"
    "validation_return_pct,validation_excess_pp,validation_drawdown_pct,validation_trades,validation_fees_usd";
void print_candidate(std::ostream& out,const Candidate& r,double capital) {
    out<<r.weight<<','<<r.band<<','<<r.step;
    print_metrics(out,r.train,r.train_hold,capital);
    print_metrics(out,r.validation,r.validation_hold,capital);
}
int optimize(int argc,char** argv) {
    if(argc==3 && std::string(argv[2])=="--help") { usage(); return 0; }
    if(argc<3) throw std::runtime_error("Usage: rebalancium optimize CSV [options]");
    auto g=parse_grid(argc,argv);
    auto q=read_csv(g.account.path);
    if(q.size()<3) throw std::runtime_error("Optimizer needs at least three prices");
    // Disjoint return intervals, with one shared boundary quote.
    std::size_t split=static_cast<std::size_t>((q.size()-1)*g.train_pct/100);
    if(split<1 || split>=q.size()-1)
        throw std::runtime_error("Training and validation each need at least one return interval");
    auto rows=select_candidates(q,g,0,split,q.size()-1);
    auto output=[&](std::ostream& out) {
        out<<"rank,weight_pct,band_pp,step,"<<metrics_header<<'\n';
        out<<std::fixed<<std::setprecision(6);
        for(std::size_t i=0;i<rows.size();++i) {
            out<<i+1<<',';
            print_candidate(out,rows[i],g.account.capital);
            out<<'\n';
        }
    };
    if(!g.account.output.empty() && std::filesystem::exists(g.account.output) &&
       std::filesystem::equivalent(g.account.path,g.account.output))
        throw std::runtime_error("Output must not overwrite input data");
    output(std::cout);
    if(!g.account.output.empty()) {
        std::ofstream out(g.account.output);
        if(!out) throw std::runtime_error("Cannot write output");
        output(out); out.flush();
        if(!out) throw std::runtime_error("Output write failed");
    }
    return 0;
}
