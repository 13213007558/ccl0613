$(function() {

    if (!$('#morris-one-line-chart').length) {
        return false;
    }

    // Demo datasets. Each dataset supplies the data and labels for every Morris
    // chart on the page. The chart structure (xkey/ykeys) stays constant; only
    // the data and labels change between datasets.
    var datasets = {
        sales: {
            label: 'Sales',
            oneLine: {
                labels: ['Sales'],
                data: [
                    { year: '2008', value: 5 },
                    { year: '2009', value: 10 },
                    { year: '2010', value: 8 },
                    { year: '2011', value: 22 },
                    { year: '2012', value: 8 },
                    { year: '2014', value: 10 },
                    { year: '2015', value: 5 }
                ]
            },
            area: {
                labels: ['iPhone', 'iPad', 'iPod Touch'],
                data: [
                    { period: '2010 Q1', a: 2666, b: null, c: 2647 },
                    { period: '2010 Q2', a: 2778, b: 2294, c: 2441 },
                    { period: '2010 Q3', a: 4912, b: 1969, c: 2501 },
                    { period: '2010 Q4', a: 3767, b: 3597, c: 5689 },
                    { period: '2011 Q1', a: 6810, b: 1914, c: 2293 },
                    { period: '2011 Q2', a: 5670, b: 4293, c: 1881 },
                    { period: '2011 Q3', a: 4820, b: 3795, c: 1588 },
                    { period: '2011 Q4', a: 15073, b: 5967, c: 5175 },
                    { period: '2012 Q1', a: 10687, b: 4460, c: 2028 },
                    { period: '2012 Q2', a: 8432, b: 5713, c: 1791 }
                ]
            },
            donut: {
                data: [
                    { label: 'Download Sales', value: 12 },
                    { label: 'In-Store Sales', value: 30 },
                    { label: 'Mail-Order Sales', value: 20 }
                ]
            },
            bar: {
                labels: ['Online', 'Retail'],
                data: [
                    { y: '2006', a: 60, b: 50 },
                    { y: '2007', a: 75, b: 65 },
                    { y: '2008', a: 50, b: 40 },
                    { y: '2009', a: 75, b: 65 },
                    { y: '2010', a: 50, b: 40 },
                    { y: '2011', a: 75, b: 65 },
                    { y: '2012', a: 100, b: 90 }
                ]
            },
            line: {
                labels: ['Online', 'Retail'],
                data: [
                    { y: '2006', a: 100, b: 90 },
                    { y: '2007', a: 75, b: 65 },
                    { y: '2008', a: 50, b: 40 },
                    { y: '2009', a: 75, b: 65 },
                    { y: '2010', a: 50, b: 40 },
                    { y: '2011', a: 75, b: 65 },
                    { y: '2012', a: 100, b: 90 }
                ]
            }
        },
        users: {
            label: 'Users',
            oneLine: {
                labels: ['Active Users'],
                data: [
                    { year: '2008', value: 12 },
                    { year: '2009', value: 18 },
                    { year: '2010', value: 27 },
                    { year: '2011', value: 33 },
                    { year: '2012', value: 41 },
                    { year: '2014', value: 52 },
                    { year: '2015', value: 60 }
                ]
            },
            area: {
                labels: ['Desktop', 'Mobile', 'Tablet'],
                data: [
                    { period: '2010 Q1', a: 3200, b: 1800, c: 900 },
                    { period: '2010 Q2', a: 3000, b: 2200, c: 1100 },
                    { period: '2010 Q3', a: 2800, b: 2600, c: 1300 },
                    { period: '2010 Q4', a: 2600, b: 3100, c: 1500 },
                    { period: '2011 Q1', a: 2500, b: 3500, c: 1700 },
                    { period: '2011 Q2', a: 2300, b: 3900, c: 1900 },
                    { period: '2011 Q3', a: 2100, b: 4300, c: 2100 },
                    { period: '2011 Q4', a: 2000, b: 4800, c: 2300 },
                    { period: '2012 Q1', a: 1800, b: 5200, c: 2500 },
                    { period: '2012 Q2', a: 1700, b: 5600, c: 2700 }
                ]
            },
            donut: {
                data: [
                    { label: 'New Users', value: 45 },
                    { label: 'Returning', value: 40 },
                    { label: 'Guest', value: 15 }
                ]
            },
            bar: {
                labels: ['Signups', 'Churn'],
                data: [
                    { y: '2006', a: 120, b: 30 },
                    { y: '2007', a: 150, b: 40 },
                    { y: '2008', a: 170, b: 55 },
                    { y: '2009', a: 210, b: 60 },
                    { y: '2010', a: 260, b: 70 },
                    { y: '2011', a: 300, b: 85 },
                    { y: '2012', a: 360, b: 90 }
                ]
            },
            line: {
                labels: ['Signups', 'Churn'],
                data: [
                    { y: '2006', a: 80, b: 20 },
                    { y: '2007', a: 110, b: 35 },
                    { y: '2008', a: 140, b: 45 },
                    { y: '2009', a: 180, b: 50 },
                    { y: '2010', a: 220, b: 65 },
                    { y: '2011', a: 270, b: 70 },
                    { y: '2012', a: 320, b: 80 }
                ]
            }
        },
        revenue: {
            label: 'Revenue',
            oneLine: {
                labels: ['Revenue'],
                data: [
                    { year: '2008', value: 8 },
                    { year: '2009', value: 14 },
                    { year: '2010', value: 11 },
                    { year: '2011', value: 25 },
                    { year: '2012', value: 19 },
                    { year: '2014', value: 28 },
                    { year: '2015', value: 34 }
                ]
            },
            area: {
                labels: ['Subscriptions', 'One-time', 'Add-ons'],
                data: [
                    { period: '2010 Q1', a: 4200, b: 2600, c: 1200 },
                    { period: '2010 Q2', a: 4500, b: 2400, c: 1300 },
                    { period: '2010 Q3', a: 4800, b: 2700, c: 1500 },
                    { period: '2010 Q4', a: 5200, b: 3100, c: 1700 },
                    { period: '2011 Q1', a: 5600, b: 2900, c: 1800 },
                    { period: '2011 Q2', a: 6000, b: 3300, c: 2000 },
                    { period: '2011 Q3', a: 6500, b: 3600, c: 2200 },
                    { period: '2011 Q4', a: 7100, b: 4200, c: 2500 },
                    { period: '2012 Q1', a: 7600, b: 4000, c: 2700 },
                    { period: '2012 Q2', a: 8200, b: 4500, c: 2900 }
                ]
            },
            donut: {
                data: [
                    { label: 'Subscriptions', value: 55 },
                    { label: 'Services', value: 30 },
                    { label: 'Licenses', value: 15 }
                ]
            },
            bar: {
                labels: ['Gross', 'Net'],
                data: [
                    { y: '2006', a: 90, b: 60 },
                    { y: '2007', a: 110, b: 75 },
                    { y: '2008', a: 130, b: 85 },
                    { y: '2009', a: 160, b: 110 },
                    { y: '2010', a: 190, b: 130 },
                    { y: '2011', a: 220, b: 150 },
                    { y: '2012', a: 260, b: 180 }
                ]
            },
            line: {
                labels: ['Gross', 'Net'],
                data: [
                    { y: '2006', a: 140, b: 90 },
                    { y: '2007', a: 120, b: 80 },
                    { y: '2008', a: 160, b: 110 },
                    { y: '2009', a: 180, b: 120 },
                    { y: '2010', a: 210, b: 140 },
                    { y: '2011', a: 240, b: 160 },
                    { y: '2012', a: 300, b: 200 }
                ]
            }
        }
    };

    // Currently selected dataset. drawMorrisCharts() always reads from this, so a
    // theme change redraws the active dataset with refreshed colors.
    var currentDataset = 'sales';

    function drawMorrisCharts() {

        var data = datasets[currentDataset];

        $('#morris-one-line-chart').empty();

        Morris.Line({
            element: 'morris-one-line-chart',
            data: data.oneLine.data,
            xkey: 'year',
            ykeys: ['value'],
            resize: true,
            lineWidth:4,
            labels: data.oneLine.labels,
            lineColors: [config.chart.colorPrimary.toString()],
            pointSize:5,
        });

        $('#morris-area-chart').empty();

        Morris.Area({
            element: 'morris-area-chart',
            data: data.area.data,
            xkey: 'period',
            ykeys: ['a', 'b', 'c'],
            labels: data.area.labels,
            hideHover: 'auto',
            resize: true,
            lineColors: [
                tinycolor(config.chart.colorPrimary.toString()).lighten(10).toString(),
                tinycolor(config.chart.colorPrimary.toString()).darken(10).toString(),
                config.chart.colorPrimary.toString()
            ],
            lineWidth:2,
            pointSize:1,
        });

        $('#morris-donut-chart').empty();

        Morris.Donut({
            element: 'morris-donut-chart',
            data: data.donut.data,
            resize: true,
            colors: [
                tinycolor(config.chart.colorPrimary.toString()).lighten(10).toString(),
                tinycolor(config.chart.colorPrimary.toString()).darken(10).toString(),
                config.chart.colorPrimary.toString()
            ],
        });

        $('#morris-bar-chart').empty();

        Morris.Bar({
            element: 'morris-bar-chart',
            data: data.bar.data,
            xkey: 'y',
            ykeys: ['a', 'b'],
            labels: data.bar.labels,
            hideHover: 'auto',
            resize: true,
            barColors: [
                config.chart.colorPrimary.toString(),
                tinycolor(config.chart.colorPrimary.toString()).darken(10).toString()
            ],
        });

        $('#morris-line-chart').empty();

        Morris.Line({
            element: 'morris-line-chart',
            data: data.line.data,
            xkey: 'y',
            ykeys: ['a', 'b'],
            labels: data.line.labels,
            hideHover: 'auto',
            resize: true,
            lineColors: [
                config.chart.colorPrimary.toString(),
                tinycolor(config.chart.colorPrimary.toString()).darken(10).toString()
            ],
        });
    }

    drawMorrisCharts();

    // Dataset switcher: update the active dataset and redraw all charts.
    $('#morris-dataset-switcher').on('click', '.btn', function() {
        var dataset = $(this).data('dataset');

        if (!datasets[dataset] || dataset === currentDataset) {
            return;
        }

        currentDataset = dataset;

        $(this).addClass('active').siblings().removeClass('active');

        drawMorrisCharts();
    });

    $(document).on("themechange", function(){
        drawMorrisCharts();
    });
});
